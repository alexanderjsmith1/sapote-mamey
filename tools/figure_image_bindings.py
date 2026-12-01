#!/usr/bin/env python3
"""Bind DOCX body images to a checked figure registry by exact image SHA-256.

Registry JSON: a nonempty list of {figure_id, image_path, sha256, caption_label?}.
Relative image paths resolve beside the registry. Each JSON object must have unique decoded field names. Each source image must match its
declared hash before the manuscript is inspected. This never renders or edits a DOCX.
Image bytes must match exactly: recompressed images remain UNREGISTERED, not guessed.
Both DrawingML blip and Office SVG svgBlip embed/link references are checked.
Expected document/relationship roots and one direct document body are required.
Register each source resource with its own unique figure_id; matches do not prove
that different formats render equivalently. Unknown image-reference forms remain held.
Headers, footers, text boxes and VML pictures are not covered by a successful body-image check.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import urljoin, urlsplit

NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'

SVG_NS = 'http://schemas.microsoft.com/office/drawing/2016/SVG/main'
IMAGE_RELATIONSHIP = NS['r'] + '/image'
IMAGE_REFERENCE_ELEMENTS = {'{' + NS['a'] + '}blip', '{' + SVG_NS + '}svgBlip'}
ASCII_FOLD = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')


def _registry_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'REGISTRY_HOLD: duplicate registry field {key!r}')
        result[key] = value
    return result


def load_registry(path: Path) -> tuple[dict, dict]:
    data = path.read_bytes()
    rows = json.loads(data, object_pairs_hook=_registry_object)
    if not isinstance(rows, list) or not rows:
        raise ValueError('REGISTRY_HOLD: nonempty JSON list required')
    by_hash, ids = {}, set()
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                               for k in ('figure_id', 'image_path', 'sha256')):
            raise ValueError('REGISTRY_HOLD: figure_id, image_path and sha256 are required')
        if row['figure_id'] in ids or not re.fullmatch('[0-9a-fA-F]{64}', row['sha256']):
            raise ValueError('REGISTRY_HOLD: duplicate figure ID or invalid SHA-256')
        if 'caption_label' in row and (not isinstance(row['caption_label'], str) or not row['caption_label'].strip()):
            raise ValueError('REGISTRY_HOLD: caption_label must be nonempty text when supplied')
        ids.add(row['figure_id'])
        image = Path(row['image_path'])
        if not image.is_absolute():
            image = path.parent / image
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        if digest != row['sha256'].lower():
            raise ValueError(f'REGISTRY_HOLD: source image hash changed: {row["figure_id"]}')
        by_hash.setdefault(digest, []).append({**row, 'image_path': str(image.absolute())})
    return by_hash, {'path': str(path.absolute()), 'sha256': hashlib.sha256(data).hexdigest()}


def _part_key(name):
    return name.translate(ASCII_FOLD)


def _part_members(archive):
    members = {}
    for info in archive.infolist():
        if info.is_dir():
            continue
        key = _part_key(info.filename)
        if key in members:
            raise ValueError('DOCX_HOLD: equivalent part names differ only by ASCII case')
        members[key] = info.filename
    return members


def _internal_member(target, members):
    # Preserve escapes as stored; do not guess a decoded ZIP item name.
    if (not target or '\\' in target or any(ord(c) <= 32 or ord(c) == 127 for c in target)
            or re.search(r'%(?![0-9a-fA-F]{2})', target)):
        return None
    try:
        uri = urlsplit(target)
    except ValueError:
        return None
    if uri.scheme or uri.netloc or '?' in target or '#' in target or '//' in uri.path:
        return None
    resolved = urljoin('/word/document.xml', target)
    if not resolved.startswith('/'):
        return None
    return members.get(_part_key(resolved[1:]))


def _check_reference(archive, rels, registry, rid, neighbor, index, members):
    rel = rels.get(rid)
    row = {'paragraph': index + 1, 'relationship_id': rid, 'neighbor_text': neighbor,
           'figure_ids': [], 'status': 'UNRESOLVED'}
    if not rel:
        row['status'] = 'MISSING_RELATIONSHIP'
    elif rel.get('TargetMode') == 'External':
        row['status'] = 'EXTERNAL_IMAGE_NOT_CHECKED'
    elif rel.get('TargetMode') not in (None, 'Internal'):
        row['status'] = 'INVALID_TARGET_MODE'
    elif rel.get('Type') != IMAGE_RELATIONSHIP:
        row['status'] = 'NONIMAGE_RELATIONSHIP'
    else:
        target = rel.get('Target', '')
        member = _internal_member(target, members)
        if member is None:
            row['status'] = 'MISSING_OR_UNSUPPORTED_MEDIA'
        else:
            image = archive.read(member)
            digest = hashlib.sha256(image).hexdigest()
            matches = registry.get(digest, [])
            row.update(media=member, sha256=digest, figure_ids=sorted(m['figure_id'] for m in matches))
            row['status'] = 'MATCHED' if matches else 'UNREGISTERED'
            labeled = [m for m in matches if m.get('caption_label')]
            if labeled:
                row['caption_matches'] = sorted(m['figure_id'] for m in labeled
                    if re.match(re.escape(m['caption_label']) + r'(?=$|[\s.:;—–-])', neighbor))
                if not row['caption_matches']:
                    row['status'] = 'CAPTION_LABEL_MISMATCH'
    return row


def audit_docx(path: Path, registry: dict) -> dict:
    content = path.read_bytes()
    results = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError('DOCX_HOLD: duplicate archive member names')
        members = _part_members(archive)
        document = ET.fromstring(archive.read(members.get(_part_key('word/document.xml'), 'word/document.xml')))
        if document.tag != '{' + NS['w'] + '}document':
            raise ValueError('DOCX_HOLD: unexpected document root')
        bodies = document.findall('w:body', NS)
        if not bodies:
            raise ValueError('DOCX_HOLD: no document body')
        if len(bodies) != 1:
            raise ValueError('DOCX_HOLD: multiple document bodies')
        body = bodies[0]
        relationships = ET.fromstring(archive.read(members.get(_part_key('word/_rels/document.xml.rels'), 'word/_rels/document.xml.rels')))
        if relationships.tag != REL + 'Relationships':
            raise ValueError('DOCX_HOLD: unexpected relationships root')
        rels = {}
        for rel in relationships.findall(REL + 'Relationship'):
            rid = rel.get('Id')
            if not rid or rid in rels:
                raise ValueError('DOCX_HOLD: missing or duplicate relationship ID')
            rels[rid] = rel.attrib
        paragraphs = list(body.iter('{' + NS['w'] + '}p'))
        texts = [''.join(t.text or '' for t in p.findall('.//w:t', NS))
                 for p in paragraphs]
        for index, paragraph in enumerate(paragraphs):
            # Report context without treating adjacency as proof of a caption mapping.
            neighbor = texts[index].strip() or next((t.strip() for t in texts[index+1:] if t.strip()), '')
            for element in paragraph.iter():
                references = [(name, element.get('{' + NS['r'] + '}' + name))
                              for name in ('embed', 'link')
                              if element.get('{' + NS['r'] + '}' + name) is not None]
                known = element.tag in IMAGE_REFERENCE_ELEMENTS
                if not known:
                    references = [(name, rid) for name, rid in references
                                  if rid not in rels or (rels[rid].get('Type') or '').endswith('/image')]
                    if not references:
                        continue
                elif not references:
                    references = [(None, None)]
                for attribute, rid in references:
                    if known:
                        row = _check_reference(archive, rels, registry, rid, neighbor, index, members)
                    else:
                        row = {'paragraph': index + 1, 'relationship_id': rid,
                               'neighbor_text': neighbor, 'figure_ids': [],
                               'status': 'UNSUPPORTED_IMAGE_REFERENCE'}
                    row.update(reference_element=element.tag, reference_attribute=attribute)
                    results.append(row)
        unsupported = len(body.findall('.//w:pict', NS)) + len(body.findall('.//w:txbxContent', NS))
    return {'document': {'path': str(path.absolute()), 'sha256': hashlib.sha256(content).hexdigest()},
            'scope': 'DOCX body DrawingML blip and Office SVG references; exact resource bytes; nearby text is context only',
            'unsupported_body_constructs': unsupported, 'images': results,
            'status': 'HOLD' if not results or unsupported or any(r['status'] != 'MATCHED' for r in results) else 'MATCHED_BODY_IMAGES'}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('document', type=Path)
    ap.add_argument('--registry', required=True, type=Path)
    args = ap.parse_args(argv)
    try:
        registry, source = load_registry(args.registry)
        result = audit_docx(args.document, registry)
        result['registry'] = source
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    except (OSError, ValueError, KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
        sys.stderr.write(f'REFUSED: {exc}\n')
        return 2
    return 0 if result['status'] == 'MATCHED_BODY_IMAGES' else 1


if __name__ == '__main__':
    raise SystemExit(main())

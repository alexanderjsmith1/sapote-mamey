import json
from types import SimpleNamespace
from mamey.package_inspector import explain_command


def test_explain_preserves_long_issue_and_names_omitted_issues(tmp_path, capsys):
    (tmp_path / 'manifest.json').write_text(json.dumps({'strain_id': 'fixture'}))
    long_issue = 'IMPORTANT: ' + 'context ' * 20 + 'the final limiting condition'
    lines = [long_issue] + [f'issue {i}' for i in range(1, 7)]
    (tmp_path / 'issue_log.md').write_text(''.join('- ' + item + '\n' for item in lines))
    assert explain_command(SimpleNamespace(package_dir=str(tmp_path))) == 0
    text = capsys.readouterr().out
    assert long_issue in text
    assert 'Issues (7)' in text
    assert '2 more (see issue_log.md)' in text

source(Sys.getenv("BIOASSAY_THEME"))
label_genus <- identical(cfg$point_labels,"genus")
# --point-labels uncrowded (or layout key a03_point_labels: uncrowded): genus pooling kept, every isolate labelled
# (including those with no 16S genus) except those in crowded groups; see uncrowded() in bioassay_paper_theme.R
label_uncrowded <- identical(cfg$point_labels,"uncrowded") || identical(prof$a03_point_labels,"uncrowded")
A03_H <- if (label_genus) 8.2 else prof$a03_height_in
if (label_uncrowded) d$lab_ok <- uncrowded(d$x, d$y, crowd_radius(prof), crowd_max(prof), aspect = A03_H / 5.6)   # --point-labels genus: every genus kept, every isolate with a 16S genus labeled
if(!is.null(prof$a03_genus_keep) && !label_genus) {
  d$genus <- ifelse(d$genus %in% prof$a03_genus_keep,d$genus,"Other genera")
}
pal <- c(pal,"Other genera"=cfg$fallback)
suffix <- switch(cfg$material,"Fraction"="fractions","HPLC fraction"="HPLC fractions","crude extract")
shapes <- setNames(rep(c(21,24,22,23,25),length.out=length(cfg$groups)),cfg$groups)
# --point-labels genus: the labels of points near the 0% MRSA row are set in one row of evenly spaced slots below the
# axis, in the order of their points, each with a leader line. This is the a04_label_column method of bioassay_a04.R
# turned on its side; with about 45 labels the repelled row touched in the PNG, and the PNG and SVG layouts differed
# (Bee Fig. S20d, 12 Nov). The points all sit at about the same height, so ordering by x gives leader lines that do
# not cross.
lrow <- NULL
if (label_genus) {
  low <- d$genus != "Unassigned" & d$y < 12
  if (any(low)) {
    xl <- c(min(-4, d$x - 3), max(105, d$x + 3))
    lrow <- d[low, c("x", "y", "strain", "genus")]
    lrow <- lrow[order(lrow$x, lrow$y, lrow$strain), ]
    slots <- if (nrow(lrow) == 1) lrow$x else seq(xl[1] + 1.5, xl[2] - 1.5, length.out = nrow(lrow))
    # as in a04, keep the leader lines from crossing: x order leaves a few crossings where points sit at different
    # heights, so swap the slots of any two crossing lines until none cross (each swap shortens the lines, so it ends)
    o <- seq_len(nrow(lrow)); LY <- -12
    side <- function(ax, ay, bx, by, cx, cy) sign((cy - ay) * (bx - ax) - (by - ay) * (cx - ax))
    crosses <- function(i, j) {
      p <- c(lrow$x[o[i]], lrow$y[o[i]], slots[i]); q <- c(lrow$x[o[j]], lrow$y[o[j]], slots[j])
      side(p[1], p[2], p[3], LY, q[1], q[2]) * side(p[1], p[2], p[3], LY, q[3], LY) < 0 &&
        side(q[1], q[2], q[3], LY, p[1], p[2]) * side(q[1], q[2], q[3], LY, p[3], LY) < 0
    }
    for (pass in 1:200) {
      swapped <- FALSE
      for (i in seq_len(nrow(lrow) - 1)) for (j in (i + 1):nrow(lrow)) if (crosses(i, j)) {
        o[c(i, j)] <- o[c(j, i)]; swapped <- TRUE
      }
      if (!swapped) break
    }
    lrow <- lrow[o, ]; lrow$lx <- slots
  }
}
p <- ggplot(d,aes(x,y,fill=genus))+
  geom_hline(yintercept=80,colour="#C9D0D9",linewidth=.3,linetype="dashed")+
  geom_vline(xintercept=80,colour="#C9D0D9",linewidth=.3,linetype="dashed")+
  # leader lines of the label row go under the points, so the marks stay whole
  {if(!is.null(lrow)) geom_segment(data=lrow, aes(x=x, y=y, xend=lx, yend=-12), inherit.aes=FALSE,
     colour="#6B7483", linewidth=.25) else NULL}+
  geom_point(aes(shape=group),size=2,colour=PUB_INK,stroke=.35)+
  # Every layer gets every point (unlabeled ones with an empty label) so each label avoids all points.
  # --point-labels genus: labels of points near the 0% MRSA row fan out in a band below the axis; the others sit next to
  # their points
  {if(label_genus) list(
     ggrepel::geom_text_repel(aes(label=ifelse(genus!="Unassigned" & y>=12, strain, "")), size=PT, family=PUB_FONT,
       seed=as.integer(Sys.getenv("BIOASSAY_REPEL_SEED","11")), max.overlaps=Inf, max.time=Inf, max.iter=1e5, point.size=3,   # 3 covers the drawn point and its outline
       box.padding=.4, point.padding=.05, force=12, force_pull=.15, min.segment.length=0, segment.colour="#6B7483", segment.size=.25),
     if (!is.null(lrow)) geom_text(data=lrow, aes(x=lx, y=-13, label=strain), inherit.aes=FALSE, size=PT, family=PUB_FONT,
       angle=90, hjust=1)) else NULL}+
  {if(label_uncrowded) ggrepel::geom_text_repel(aes(label=ifelse(lab_ok, strain, "")), size=PT, family=PUB_FONT,
       seed=as.integer(Sys.getenv("BIOASSAY_REPEL_SEED","11")), max.overlaps=Inf, max.time=Inf, max.iter=1e5, point.size=3,
       box.padding=.4, point.padding=.05, force=12, force_pull=.15, min.segment.length=0, segment.colour="#6B7483",
       segment.size=.25) else NULL}+
  scale_shape_manual(values=shapes,name=if(is.null(prof$group_axis_label))"Source" else prof$group_axis_label)+scale_fill_manual(values=pal,labels=genlab,name="Genus (16S rRNA)")+
  scale_x_continuous(limits=c(min(-4,d$x-3),max(105,d$x+3)),breaks=seq(0,100,25),labels=function(v)paste0(v,"%"))+
  scale_y_continuous(limits=c(if(label_genus) -32 else min(-4,d$y-3),if(label_genus) 118 else max(105,d$y+3)),breaks=seq(0,100,25),labels=function(v)paste0(v,"%"))+
  labs(x=sp_md(paste("Best inhibition of P. larvae (either strain),",suffix)),y=paste("Best inhibition of MRSA,",suffix))+house()+
  guides(fill=guide_legend(ncol=3,byrow=TRUE,order=1,override.aes=list(shape=21)),shape=guide_legend(nrow=1,order=2))
if(!isTRUE(prof$a03_source_shape))p<-p+guides(shape="none")
save_candidate(p,5.6,A03_H)

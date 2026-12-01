source(Sys.getenv("BIOASSAY_THEME"))
library(ggrepel)
shapes <- setNames(rep(c(21,24,22,23,25),length.out=length(cfg$groups)),cfg$groups)
# --point-labels genus (a CLI option shared with A03) overrides the layout key a04_point_labels
lab_mode <- if (identical(cfg$point_labels, "genus")) "genus" else if (identical(cfg$point_labels, "uncrowded")) "uncrowded" else if (is.null(prof$a04_point_labels)) "all" else prof$a04_point_labels
d$label <- switch(lab_mode,
  all = ifelse(d$genus!="Unassigned" & (cfg$material=="Fraction" | d$x>=10 | d$y>=10),d$strain,""),
  strong = ifelse(d$x>=80 & d$y>=80,d$strain,""),     # strong (>=80%) against both targets; leader lines below
  either = ifelse(d$x>=80 | d$y>=80,d$strain,""),     # card 472 (owner, 21 Oct, Attine Fig. S19: "the long arrows are very awkward"): strong against either target
  none = rep("",nrow(d)),
  nonzero = ifelse(d$x>0 | d$y>0,d$strain,""),    # every isolate not at 0% against both targets, any genus
  genus = ifelse(d$genus!="Unassigned" & d$x>=12 & d$y>=12,d$strain,""),
  uncrowded = ifelse(uncrowded(d$x, d$y, crowd_radius(prof), crowd_max(prof),
                               aspect = (if (is.null(prof$a04_height_in)) 5.8 else as.numeric(prof$a04_height_in)) / 7), d$strain, ""),   # the edge labels go in the slot row and column below
  stop("a04_point_labels must be all, strong, either, nonzero, none, genus or uncrowded"))
# a04_label_max (card 472; owner, 21 Oct, Moss Fig. S10a: "omit 4 of them and state that the full data is in a table"):
# when more points qualify for a label, keep the ones strongest against both targets (highest of the two lower values,
# then the higher, then strain), and say how many were labelled; the full list is in the paper's table.
if (!is.null(prof$a04_label_max)) {
  k <- which(d$label != "")
  if (length(k) > as.integer(prof$a04_label_max)) {
    keep <- k[order(-pmin(d$x[k], d$y[k]), -pmax(d$x[k], d$y[k]), d$strain[k])][seq_len(as.integer(prof$a04_label_max))]
    d$label[setdiff(k, keep)] <- ""
    message(sprintf("a04 labels: %d of %d qualifying points labelled (a04_label_max)", length(keep), length(k)))
  }
}
suffix <- switch(cfg$material,"Fraction"="fractions","HPLC fraction"="HPLC fractions","crude extract")
# a04_point_size / a04_text_pt / a04_axis_ticks (bioassay_layouts.json): a collection with few isolates can draw larger
# points and text and an axis line with tick marks (the owner, 19 Oct, Attine Figs. S4a/S4b: "make the data points and text
# much larger ... the x-axis needs that '-'"). Defaults keep the earlier drawing.
PSIZE <- if (is.null(prof$a04_point_size)) 2 else as.numeric(prof$a04_point_size)
TPT <- if (is.null(prof$a04_text_pt)) 8 else as.numeric(prof$a04_text_pt)
# a04_label_column: labels of the crowded low corner (both values under 35%) are set in one column in the empty space
# to the right, sorted by height, each with a leader line, instead of being repelled; with larger text the repelled
# labels touched there and their positions changed from run to run (Attine Fig. S4a, 19 Oct).
lcol <- NULL
if (isTRUE(prof$a04_label_column) && lab_mode != "genus") {
  crowd <- d$label != "" & d$x < 35 & d$y < 35
  if (sum(crowd) >= 4) {   # a column only helps a real crowd
    lcol <- d[crowd, c("x", "y", "label")]
    LX <- 45; slots <- seq(-4, 48, length.out = nrow(lcol))
    # order the column so the leader lines cross as little as possible: try a range of common slopes, sort the points
    # by where a line of that slope from each point meets the column, and keep the order with the fewest crossings
    crossings <- function(o) {
      a <- lcol[o, ]; a$ly <- slots; n <- 0
      for (i in seq_len(nrow(a) - 1)) for (j in (i + 1):nrow(a)) {
        # segments (x,y)->(LX,ly); they cross if their vertical order flips between the right-most start and LX
        x0 <- max(a$x[i], a$x[j])
        yi <- a$y[i] + (a$ly[i] - a$y[i]) * (x0 - a$x[i]) / (LX - a$x[i])
        yj <- a$y[j] + (a$ly[j] - a$y[j]) * (x0 - a$x[j]) / (LX - a$x[j])
        if (sign(yi - yj) != 0 && sign(yi - yj) != sign(a$ly[i] - a$ly[j])) n <- n + 1
      }
      n
    }
    best <- NULL; bestn <- Inf
    for (s in seq(-1, 3, by = 0.05)) {
      o <- order(lcol$y + s * (LX - lcol$x), lcol$x)
      k <- crossings(o)
      if (k < bestn) { bestn <- k; best <- o }
    }
    lcol <- lcol[best, ]; lcol$lx <- LX; lcol$ly <- slots
    d$label[crowd] <- ""
  }
}
# --point-labels genus: every isolate with a 16S genus is labelled, the Candida-vs-MRSA lookup page that Bee Fig. S20d is
# for P. larvae vs MRSA. Points pile up along both 0% edges here, so the labels of points near 0% MRSA (y < 12) go in a
# row of slots below the axis, and those of points near 0% Candida (x < 12, y >= 12) in a column of slots left of the
# axis, each joined to its point by a leader line (the a04_label_column method, set along both edges). Each slot sits
# as close to its own point as the spacing allows: a run of crowded labels is centred on its points (pack1d). The
# spacing is 1.2 times the text height at the printed size. When the row cannot hold every label at that spacing, it
# alternates two depths, and the deeper labels keep a vertical leader end that passes between the upper ones. Slots
# are then swapped until no two leader lines cross; each swap shortens the lines, so it ends (capped at 200 passes).
# The layout has no randomness or time limit.
GENUS_H <- 8.6                                                     # page height in genus mode, inches
XL <- c(-27, max(118, d$x + 3)); YL <- c(-40, max(118, d$y + 3))   # room for the slot row and column
# data units per inch of the panel: the panel is the page less the axis titles, ticks and margins (about 0.75 in across)
# and less the axis and legend block below it (about 2.9 in); the label overlap check confirms the spacing
gap_x <- 1.2 * TPT / 72 * diff(XL) / (PRINT_WIDTH_IN - 0.75)
gap_y <- 1.2 * TPT / 72 * diff(YL) / (GENUS_H - 2.9)
pack1d <- function(t, s, lo, hi) {   # sorted targets t -> positions >= s apart in [lo, hi], each as near its target as possible
  n <- length(t)
  if (n == 1) return(min(max(t, lo), hi))
  if ((n - 1) * s > hi - lo) return(seq(lo, hi, length.out = n))
  cl <- as.list(seq_len(n))
  pos <- function(m) min(max(mean(t[m]) - (length(m) - 1) * s / 2, lo), hi - (length(m) - 1) * s)
  repeat {   # merge neighbouring runs that overlap until none do
    st <- vapply(cl, pos, 0); k <- which(head(st, -1) + lengths(head(cl, -1)) * s > tail(st, -1) + 1e-9)[1]
    if (is.na(k)) break
    cl[[k]] <- c(cl[[k]], cl[[k + 1]]); cl[[k + 1]] <- NULL
  }
  unlist(lapply(cl, function(m) pos(m) + (seq_along(m) - 1) * s))
}
uncross <- function(px, py, sx, sy) {   # points (px, py) joined to slots (sx, sy); returns the point order per slot
  o <- seq_along(px)
  side <- function(ax, ay, bx, by, cx, cy) sign((cy - ay) * (bx - ax) - (by - ay) * (cx - ax))
  cross <- function(i, j) {
    a <- c(px[o[i]], py[o[i]], sx[i], sy[i]); b <- c(px[o[j]], py[o[j]], sx[j], sy[j])
    side(a[1], a[2], a[3], a[4], b[1], b[2]) * side(a[1], a[2], a[3], a[4], b[3], b[4]) < 0 &&
      side(b[1], b[2], b[3], b[4], a[1], a[2]) * side(b[1], b[2], b[3], b[4], a[3], a[4]) < 0
  }
  if (length(px) > 1) for (pass in 1:200) {
    swapped <- FALSE
    for (i in seq_len(length(px) - 1)) for (j in (i + 1):length(px)) if (cross(i, j)) { o[c(i, j)] <- o[c(j, i)]; swapped <- TRUE }
    if (!swapped) break
  }
  o
}
grow <- gcol <- NULL
if (lab_mode == "genus") {
  low <- d$genus != "Unassigned" & d$y < 12
  left <- d$genus != "Unassigned" & d$y >= 12 & d$x < 12
  if (any(low)) {
    grow <- d[low, c("x", "y", "strain")]; grow <- grow[order(grow$x, grow$y, grow$strain), ]
    n <- nrow(grow); lo <- XL[1] + 2; hi <- XL[2] - 2
    tiers <- if ((n - 1) * gap_x > hi - lo) 2 else 1        # two depths when one row cannot hold the labels
    grow$lx <- pack1d(grow$x, gap_x / tiers, lo, hi)
    grow$ly <- if (tiers == 2) ifelse(seq_len(n) %% 2 == 1, -12, -26) else -12
    o <- uncross(grow$x, grow$y, grow$lx, rep(-12, n))   # the slanted part of every leader ends at -12
    grow[, c("x", "y", "strain")] <- grow[o, c("x", "y", "strain")]
  }
  if (any(left)) {
    gcol <- d[left, c("x", "y", "strain")]; gcol <- gcol[order(gcol$y, gcol$x, gcol$strain), ]
    gcol$ly <- pack1d(gcol$y, gap_y, -4, YL[2] - 2)   # the column may run below 0: the row hangs below -12
    gcol$lx <- -12
    o <- uncross(gcol$x, gcol$y, gcol$lx, gcol$ly)
    gcol[, c("x", "y", "strain")] <- gcol[o, c("x", "y", "strain")]
  }
}
GRID <- ggplot2::calc_element("panel.grid.major", house())   # genus mode draws the theme's grid inside the data area only
p <- ggplot(d,aes(x,y,fill=genus))+
  {if (lab_mode == "genus") list(
     annotate("segment", x=rep(0, 5), xend=XL[2], y=seq(0, 100, 25), yend=seq(0, 100, 25), colour=GRID$colour, linewidth=GRID$linewidth),
     annotate("segment", x=seq(0, 100, 25), xend=seq(0, 100, 25), y=0, yend=YL[2], colour=GRID$colour, linewidth=GRID$linewidth),
     annotate("segment", x=0, xend=XL[2], y=80, yend=80, colour="#C9D0D9", linewidth=.3, linetype="dashed"),
     annotate("segment", x=80, xend=80, y=0, yend=YL[2], colour="#C9D0D9", linewidth=.3, linetype="dashed"))
   else list(geom_hline(yintercept=80,colour="#C9D0D9",linewidth=.3,linetype="dashed"),
             geom_vline(xintercept=80,colour="#C9D0D9",linewidth=.3,linetype="dashed"))}+
  geom_point(aes(shape=group),size=PSIZE,colour=PUB_INK,stroke=.35)+
  # leader lines and wider spacing for the labelled subsets, so a label in a cluster points at its own point
  {if (lab_mode == "genus")
     # A03 genus-mode spacing; iteration-bound (max.time is a safety cap only) so the layout does not depend on machine speed
     geom_text_repel(aes(label=label),size=TPT/ggplot2::.pt,family=PUB_FONT,seed=as.integer(Sys.getenv("BIOASSAY_REPEL_SEED","11")),
                     max.overlaps=Inf,max.time=Inf,max.iter=5e4,point.size=3,box.padding=.4,point.padding=.05,force=12,force_pull=.15,
                     min.segment.length=0,segment.colour="#6B7483",segment.size=.25,xlim=c(0,NA),ylim=c(0,NA))
   else
  geom_text_repel(aes(label=label),size=TPT/ggplot2::.pt,family=PUB_FONT,seed=as.integer(Sys.getenv("BIOASSAY_REPEL_SEED","11")),max.overlaps=Inf,max.time=Inf,
                  segment.colour=if(lab_mode %in% c("strong","either","nonzero","uncrowded"))"#6B7483" else NA,segment.size=.25,min.segment.length=0,point.size=PSIZE,   # point.size = the drawn point size, so labels clear the points
                  
                  box.padding=as.numeric(Sys.getenv("BIOASSAY_REPEL_PAD","1"))*(if(lab_mode %in% c("strong","nonzero")).5 else .2)*TPT/8,point.padding=as.numeric(Sys.getenv("BIOASSAY_REPEL_PAD","1"))*if(lab_mode %in% c("strong","either","nonzero")).35 else .15,
                  force=(if(lab_mode %in% c("strong","nonzero"))3 else 1)*TPT/8,max.iter=if(lab_mode %in% c("strong","nonzero"))50000 else 10000)}+
  scale_shape_manual(values=shapes,name=if(is.null(prof$group_axis_label))"Source" else prof$group_axis_label)+scale_fill_manual(values=pal,labels=genlab,name="Genus (16S rRNA)")+
  scale_x_continuous(limits=if (lab_mode == "genus") XL else c(min(-5,d$x-4),max(112,d$x+4)),breaks=seq(0,100,25),labels=function(v)paste0(v,"%"))+
  scale_y_continuous(limits=if (lab_mode == "genus") YL else c(min(-5,d$y-4),max(112,d$y+4)),breaks=seq(0,100,25),labels=function(v)paste0(v,"%"))+
  labs(x=sp_md(paste0("Best inhibition of ",if(is.null(prof$a04_candida_axis_label))"Candida sp." else prof$a04_candida_axis_label,", ",suffix)),y=paste("Best inhibition of MRSA,",suffix))+house()+
  guides(fill=guide_legend(ncol=if (TPT > 8) 2 else 3,byrow=TRUE,order=1,override.aes=list(shape=21)),shape=guide_legend(nrow=1,order=2))   # larger text: two legend columns fit the width
# a04_legend_compact (card 472; owner, 21 Oct, Moss Fig. S10b: "Try to get the Genus and Source group keys to take up 1 line
# each"): with this many genera or fewer, the genus key is one line with its title on the left, like the source key; with
# more, the title sits above the keys and the keys pack in four columns instead of spreading across the page.
if (!is.null(prof$a04_legend_compact)) {
  ng <- length(unique(d$genus))
  p <- p + guides(fill = if (ng <= as.integer(prof$a04_legend_compact))
                    guide_legend(nrow=1, title.position="left", order=1, override.aes=list(shape=21))
                  else guide_legend(ncol=4, byrow=TRUE, title.position="top", order=1, override.aes=list(shape=21)),
                  shape=guide_legend(nrow=1, title.position="left", order=2)) +
    theme(legend.box="vertical", legend.box.just="left")
}
if(!isTRUE(prof$a04_source_shape))p<-p+guides(shape="none")
if (TPT != 8) p <- p + theme(text=element_text(size=TPT),axis.text=element_text(size=TPT),
                             axis.text.x.bottom=element_markdown(size=TPT),axis.text.y.left=element_markdown(size=TPT),   # house() sets these by name
                             axis.title=element_markdown(size=TPT,colour=TITLE_COL),axis.title.x=element_markdown(size=TPT,colour=TITLE_COL),
                             axis.title.y=element_markdown(size=TPT,colour=TITLE_COL),
                             legend.text=element_markdown(size=TPT),legend.title=element_text(size=TPT))
if (!is.null(lcol)) {
  seg <- geom_segment(data=lcol,aes(x=x,y=y,xend=lx-1.2,yend=ly),inherit.aes=FALSE,colour="#6B7483",linewidth=.25)
  p$layers <- c(list(seg), p$layers)   # leader lines under the points
  p <- p + geom_text(data=lcol,aes(x=lx,y=ly,label=label),inherit.aes=FALSE,hjust=0,size=TPT/ggplot2::.pt,family=PUB_FONT)
}
if (lab_mode == "genus") {
  segs <- list()
  if (!is.null(grow)) {
    segs <- c(segs, list(geom_segment(data=grow, aes(x=x, y=y, xend=lx, yend=-12), inherit.aes=FALSE, colour="#6B7483", linewidth=.25),
                         geom_segment(data=grow[grow$ly < -12, ], aes(x=lx, y=-12, xend=lx, yend=ly + 1), inherit.aes=FALSE,
                                      colour="#6B7483", linewidth=.25)))
    p <- p + geom_text(data=grow, aes(x=lx, y=ly - 1, label=strain), inherit.aes=FALSE, size=TPT/ggplot2::.pt, family=PUB_FONT, angle=90, hjust=1)
  }
  if (!is.null(gcol)) {
    segs <- c(segs, list(geom_segment(data=gcol, aes(x=x, y=y, xend=lx, yend=ly), inherit.aes=FALSE, colour="#6B7483", linewidth=.25)))
    p <- p + geom_text(data=gcol, aes(x=lx - 1, y=ly, label=strain), inherit.aes=FALSE, size=TPT/ggplot2::.pt, family=PUB_FONT, hjust=1)
  }
  ip <- which(vapply(p$layers, function(l) inherits(l$geom, "GeomPoint"), logical(1)))[1]
  p$layers <- append(p$layers, segs, after = ip - 1)   # leader lines over the grid and 80% lines, under the points
  p <- p + theme(panel.grid.major=element_blank())
}
if (isTRUE(prof$a04_axis_ticks)) p <- p + theme(axis.line=element_line(colour=PUB_INK,linewidth=.3),
                                                axis.ticks=element_line(colour=PUB_INK,linewidth=.3),axis.ticks.length=unit(3,"pt"))
if(isTRUE(prof$split_candida) && !isTRUE(prof$a04_pool_candida)) {   # a04_pool_candida: one Candida axis even when A01 splits
  d$target <- factor(d$target,levels=c("C. albicans","C. auris","C. albicans or C. auris (not recorded)"))
  p$data <- d
  p <- p + facet_wrap(~target,nrow=1,drop=FALSE,labeller=label_wrap_gen(width=22)) +
    labs(x=paste("Best inhibition,",suffix)) +
    theme(panel.spacing.x=unit(12,"pt"))
}
save_candidate(p,7,if (lab_mode == "genus") GENUS_H else if (is.null(prof$a04_height_in)) 5.8 else as.numeric(prof$a04_height_in))   # a04_height_in: room for larger labels

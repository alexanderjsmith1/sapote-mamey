a <- commandArgs(TRUE); D <- a[1]; TOOLS <- a[2]; O <- a[3]
source(file.path(TOOLS,"sapote_pub_layout.R")); source(file.path(TOOLS,"sapote_min_text.R"))
suppressPackageStartupMessages({ library(dplyr); library(ggchicklet) })
FAMCOL <- c(PKS = "#C44E52", NRPS = "#3C6E9F", RiPP = "#5E9A4E", Terpene = "#E0A030", `Other classes` = "#8C7AA9")
input <- file.path(D, "fig_016d_class_summary.tsv")
refuse <- function(reason) stop(paste("CLASS_COUNTS_INPUT_REFUSED:", reason), call. = FALSE)
widths <- count.fields(input, sep = "\t", quote = '"', comment.char = "")
widths <- widths[!is.na(widths)]
if (length(widths) < 2L || any(widths != widths[1L]))
  refuse("expected a header and complete TSV rows")
s <- read.delim(input, check.names = FALSE, stringsAsFactors = FALSE)
required <- c("display", "family", "regions", "genomes")
if (anyDuplicated(names(s)) || !all(required %in% names(s)))
  refuse("expected unique columns including display, family, regions and genomes")
for (field in c("display", "family")) {
  if (anyNA(s[[field]]) || any(!nzchar(trimws(s[[field]]))))
    refuse(paste(field, "must be present on every row"))
}
for (field in c("regions", "genomes")) {
  counts <- s[[field]]
  if (!is.numeric(counts) || any(!is.finite(counts) | counts < 0 | counts != trunc(counts)))
    refuse(paste(field, "must contain nonnegative whole counts"))
}
if (any(s$genomes > s$regions))
  refuse("genomes cannot exceed regions")
s <- filter(s, family != "Saccharide", regions >= 3) %>% arrange(regions)
if (!nrow(s) || anyDuplicated(s$display) || any(!s$family %in% names(FAMCOL)))
  refuse("expected eligible rows with unique display labels and known families")
s$display <- factor(s$display, levels = s$display)
s$lab <- paste0(s$regions, " (", s$genomes, ")")
fams <- intersect(names(FAMCOL), unique(s$family))
p <- ggplot(s, aes(x = display, y = regions, fill = family)) +
  geom_chicklet(width = 0.74, radius = grid::unit(1, "pt"), colour = NA) +
  geom_text(aes(label = lab), hjust = -0.08, size = 6 / .pt, colour = PUB_SUB, family = PUB_FONT) +
  coord_flip() + scale_fill_manual(values = FAMCOL[fams], breaks = fams, name = NULL, guide = guide_legend(ncol = 1)) +
  scale_y_continuous(expand = expansion(mult = c(0, 0.24))) +
  labs(x = NULL, y = "Regions carrying the class (genomes)") +
  theme_pub(7) + theme(panel.grid.major.y = element_blank(),
                       legend.position = "inside", legend.position.inside = c(0.98, 0.04), legend.justification = c(1, 0),
                       legend.key.size = unit(7, "pt"), legend.key.spacing.y = unit(1, "pt"),
                       axis.text.y = ggtext::element_markdown(size = 6), axis.text.y.left = ggtext::element_markdown(size = 6, margin = margin(r = 1)),
                       axis.text.x.bottom = ggtext::element_markdown(size = 7), axis.title.x = element_text(size = 7),
                       legend.text = ggtext::element_markdown(size = 7), plot.margin = margin(3, 4, 3, 2))
out <- file.path(O,"class_counts.png")
stopifnot(!file.exists(out))
mt_save(p,tools::file_path_sans_ext(out),3.4,4.2,list(min_text_pt=8,print_width=3.4,dpi=600))

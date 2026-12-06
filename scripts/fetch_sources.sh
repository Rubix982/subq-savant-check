#!/bin/sh
# Downloads SubQ's pages, script bundles and chart images into sources/raw. They are SubQ's files, so the repository
# keeps only their SHA-256 fingerprints (sources/raw/SHA256SUMS, taken 6 Dec 2026 04:07 UTC); this gets them again and
# checks them. Plain curl with its default user agent. It won't overwrite copies that are already there.
#
#     sh scripts/fetch_sources.sh
set -eu
cd "$(dirname "$0")/../sources/raw"
if [ -e subq.ai.html ]; then echo "sources/raw already holds the pages; move them away to fetch again"; exit 0; fi
mkdir -p assets images
get() { curl -fsSL -o "$1" "$2"; }
get subq.ai.html https://subq.ai/
get subq.ai_pricing.html https://subq.ai/pricing
get subq.ai_introducing-subq-savant.html https://subq.ai/introducing-subq-savant
get subq.ai_how-ssa-makes-long-context-practical.html https://subq.ai/how-ssa-makes-long-context-practical
get subq.ai_subq-1-1-small-technical-report.html https://subq.ai/subq-1-1-small-technical-report
for f in enterprise-z4wz-LhS.js index-B6Ouypj2.js index-Bx3RuY9P.js index-Cl_mG6Ed.js SiteChrome-CN8QZgc6.js StaticPage-BIM1pgIb.js; do
  get "assets/$f" "https://subq.ai/assets/$f" || echo "assets/$f is gone: SubQ has rebuilt its site since 6 Dec 2026"
done
for f in compute-comparison output-speed ruler time-to-first-token; do get "images/$f.png" "https://subq.ai/images/blog/subq-savant/$f.png"; done
shasum -a 256 -c SHA256SUMS || echo "some files differ from the 6 Dec 2026 copies: SubQ has changed them since"

#!/usr/bin/env bash
# 组装 GitHub Pages 站点：site/ 下的页面 + examples/ 里的结构图 PNG 与离线交互看板 HTML。
# 用法（仓库根目录）：bash site/build.sh _site
set -euo pipefail
out="${1:-_site}"
rm -rf "$out"
mkdir -p "$out"
cp site/index.html site/favicon.svg site/og-image.png site/dashboard-demo-zh.webp site/dashboard-demo-en.webp "$out/"
for dir in examples/*/; do
  sym="$(basename "$dir")"
  mkdir -p "$out/examples/$sym"
  if [ -f "$dir${sym}_preview.png" ] && [ -f "$dir${sym}_dashboard.html" ]; then
    cp "$dir${sym}_preview.png" "$dir${sym}_dashboard.html" "$out/examples/$sym/"
  elif [ -f "${dir}watchlist_workbench.html" ]; then
    cp "${dir}watchlist_workbench.html" "$out/examples/$sym/"
  fi
done
touch "$out/.nojekyll"

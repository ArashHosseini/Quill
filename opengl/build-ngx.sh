#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
sdk="${GNM_NGX_SDK:-$HOME/.local/share/gnm-head/ngx}"
out="${GNM_NGX_BUILD:-$HOME/.local/share/quill/bridge}"
mkdir -p "$out"
g++ -std=c++17 -O3 -shared -fPIC -Wall -Wl,-z,defs -o "$out/gnm_ngx.so" ngx.cpp \
    -isystem "$sdk/include" -I"${VULKAN_HEADERS:-$sdk/vulkan/include}" \
    "$sdk/lib/Linux_x86_64/libnvsdk_ngx.a" -l:libvulkan.so.1 -ldl -lGL

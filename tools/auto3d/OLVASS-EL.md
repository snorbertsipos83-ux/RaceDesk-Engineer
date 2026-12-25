A forgatható autó elkészítése (csak fejlesztéshez):
npm i three@0.180 esbuild @gltf-transform/core @gltf-transform/extensions @gltf-transform/functions sharp
node conv.mjs <eredeti.glb> auto_bmw_m4_gt3.glb
npx esbuild auto3d.src.js --bundle --minify --format=iife --global-name=Auto3D --legal-comments=inline --target=es2020 --outfile=../../pc/web/auto3d.js

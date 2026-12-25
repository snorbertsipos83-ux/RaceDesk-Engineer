A forgatható, rácsos autó elkészítése (csak fejlesztéshez). A formát az auto3d.src.js számolja, nincs külön modellfájl.
npm i three@0.180 esbuild
npx esbuild auto3d.src.js --bundle --minify --format=iife --global-name=Auto3D --legal-comments=inline --target=es2020 --outfile=../../pc/web/auto3d.js
Az auto_racs.png (állókép a WebGL nélküli eszközökhöz) az `allokep(440,1020)` hívás eredménye.

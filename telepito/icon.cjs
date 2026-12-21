const fs=require("fs"), sharp=require("sharp");
(async()=>{
 const sizes=[16,20,24,32,40,48,64,96,128,256],header=Buffer.alloc(6+16*sizes.length);
 header.writeUInt16LE(1,2);header.writeUInt16LE(sizes.length,4);
 const parts=[header];let offset=header.length;
 for(const [i,n] of sizes.entries()){
   const png=await sharp("pc/web/rd.svg",{density:288}).resize(n,n).png().toBuffer();
   let data=png;
   if(n<256){
    const rgba=await sharp(png).ensureAlpha().raw().toBuffer();
    const stride=Math.ceil(n/32)*4;
    data=Buffer.alloc(40+n*n*4+n*stride);
    data.writeUInt32LE(40);data.writeInt32LE(n,4);data.writeInt32LE(n*2,8);
    data.writeUInt16LE(1,12);data.writeUInt16LE(32,14);data.writeUInt32LE(n*n*4,20);
    for(let y=0;y<n;y++)for(let x=0;x<n;x++){
      const a=4*((n-y-1)*n+x),b=40+4*(y*n+x);
      data[b]=rgba[a+2];data[b+1]=rgba[a+1];data[b+2]=rgba[a];data[b+3]=rgba[a+3];
      if(!rgba[a+3])data[40+n*n*4+y*stride+(x>>3)]|=128>>(x%8);
    }
   }else fs.writeFileSync("pc/web/rd.png",png);
   const p=6+i*16;header[p]=header[p+1]=n%256;header.writeUInt16LE(1,p+4);header.writeUInt16LE(32,p+6);
   header.writeUInt32LE(data.length,p+8);header.writeUInt32LE(offset,p+12);parts.push(data);offset+=data.length;
 }
 fs.writeFileSync("pc/web/rd.ico",Buffer.concat(parts));
})();

export async function loadMask(url:string):Promise<HTMLCanvasElement>{
 const img=new Image();img.src=url;await img.decode();
 const c=document.createElement('canvas');c.width=img.naturalWidth;c.height=img.naturalHeight;
 const ctx=c.getContext('2d',{willReadFrequently:true});if(!ctx)throw Error('Mask canvas unavailable');
 ctx.drawImage(img,0,0);const data=ctx.getImageData(0,0,c.width,c.height);
 for(let i=0;i<data.data.length;i+=4){const a=data.data;const b=.2126*a[i]+.7152*a[i+1]+.0722*a[i+2];a[i]=a[i+1]=a[i+2]=255;a[i+3]=b>180?255:0;}
 ctx.putImageData(data,0,0);return c;
}

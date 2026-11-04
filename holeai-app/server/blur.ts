// Blurred previews for paid drops (owner 2026-10-12: "native blurred previews of images and videos, automatic"). Made from the
// vault item's own thumbnail (photos and videos both have one), blurred hard enough that nothing paid shows through. Telegram's
// spoiler is not a paywall (one tap reveals it), so the preview itself is the blur.
import sharp from 'sharp';

export const PREVIEW_WIDTH=720;
export async function blurPreview(image:Uint8Array,{width=PREVIEW_WIDTH,sigma=38}:{width?:number;sigma?:number}={}):Promise<Uint8Array>{
  // Downscale first: a small image blurred hard keeps only colour and shape, then it is scaled back up for the chat.
  const small=await sharp(image).rotate().resize({width:96,withoutEnlargement:false}).blur(Math.max(0.3,sigma/8)).toBuffer();
  return new Uint8Array(await sharp(small).resize({width}).blur(sigma).modulate({brightness:0.92}).jpeg({quality:78}).toBuffer());
}

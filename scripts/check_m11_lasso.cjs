// M11 user journey, run by check_m10_ui.cjs with M11_UI=1 (retina DPR=2).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

module.exports = async function checkLasso({page, counts, shot}) {
  await page.setViewportSize({width:1440,height:1000});
  await page.getByRole('tab',{name:'3D Viewer',exact:true}).click();
  await page.getByRole('region',{name:'Khung Volume 3D',exact:true}).waitFor();
  if (!await page.getByRole('heading',{name:'Freeform Clipping',exact:true}).isVisible()) {
    await page.getByRole('button',{name:'Clipping',exact:true}).click();
  }
  await page.getByRole('heading',{name:'Freeform Clipping',exact:true}).waitFor();
  for (const old of ['Clipping Plane','Hướng cắt LPS','Vị trí cắt (mm)','Invert Clipping']) {
    assert(!await page.getByLabel(old,{exact:true}).count(), `Old plane control remains: ${old}`);
  }
  const lasso = page.getByLabel('Vẽ đường bao Lasso 3D',{exact:true});
  const region = page.getByRole('region',{name:'Khung Volume 3D',exact:true});
  const frameSignature = () => page.evaluate(async () => {
    const view=window.trame.refs.volume_view;
    if(!view) return null;
    const blob=await view.captureImage();
    if(!blob.type.startsWith('image/')) return null;
    const hash=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer());
    return Array.from(new Uint8Array(hash)).join(',');
  });
  const settleFrame = async (differentFrom=null) => {
    const deadline=Date.now()+12000;
    let previous=null, since=Date.now();
    while(Date.now()<deadline) {
      const current=await frameSignature();
      if(current && current!==differentFrom) {
        if(current!==previous) {previous=current;since=Date.now();}
        else if(Date.now()-since>300) {
          await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
          return current;
        }
      }
      await pause(100);
    }
    throw Error('The remote image stream did not settle');
  };
  const history = async (undo, redo) => {
    await page.getByText(`Undo ${undo} · Redo ${redo}`,{exact:true}).waitFor();
    await page.waitForFunction(() => !document.querySelector('.lasso-busy'));
    await pause(350);
  };
  const image = async () => {
    const rect = await region.boundingBox();
    return page.screenshot({clip:{x:rect.x+6,y:rect.y+6,width:rect.width-12,height:rect.height-45}});
  };
  const difference = async (first, second) => page.evaluate(async sources => {
    const load = source => new Promise((resolve,reject) => {
      const image = new Image(); image.onload=()=>resolve(image); image.onerror=reject; image.src=source;
    });
    const images = await Promise.all(sources.map(load));
    const canvas = document.createElement('canvas');
    canvas.width=images[0].width; canvas.height=images[0].height;
    const ctx=canvas.getContext('2d');
    const pixels=images.map(image=>{ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0);return ctx.getImageData(0,0,canvas.width,canvas.height).data;});
    let changed=0;
    for(let i=0;i<pixels[0].length;i+=4) {
      if(Math.max(...[0,1,2].map(k=>Math.abs(pixels[0][i+k]-pixels[1][i+k])))>5) changed++;
    }
    return changed;
  },[first,second].map(buffer=>'data:image/png;base64,'+buffer.toString('base64')));
  const waitImage = async (reference, matches, message) => {
    const deadline=Date.now()+12000;
    let changed=-1;
    while(Date.now()<deadline) {
      const current=await image();
      changed=await difference(reference,current);
      if(matches(changed)) return current;
      await pause(150);
    }
    throw Error(`${message}; changed pixels=${changed}`);
  };
  const beginStroke = async polygon => {
    const rect = await lasso.boundingBox();
    await page.mouse.move(rect.x+polygon[0][0]*rect.width,rect.y+polygon[0][1]*rect.height);
    await page.mouse.down();
    for (const [u,v] of polygon.slice(1)) await page.mouse.move(rect.x+u*rect.width,rect.y+v*rect.height,{steps:8});
  };
  const stroke = async polygon => {await beginStroke(polygon);await page.mouse.up();};
  const beforePreset=await settleFrame();
  await page.getByRole('button',{name:'Reset Clipping',exact:true}).click();
  await page.getByRole('combobox',{name:'Preset 3D',exact:true}).press('Enter');
  await page.getByRole('option',{name:'CTA',exact:true}).click();
  await settleFrame(beforePreset);
  await page.getByRole('button',{name:'Lasso',exact:true}).click();
  await page.getByRole('button',{name:'Remove Inside',exact:true}).click();
  await lasso.waitFor();
  await settleFrame();
  const full = await image();
  if(process.env.M10_SCREENSHOTS) fs.writeFileSync(path.join(process.env.M10_SCREENSHOTS,'m11-composite-reference.png'),full);
  const beforeDraw = counts();
  await beginStroke([[.1,.1],[.52,.1],[.52,.9],[.1,.9],[.1,.1]]);
  await page.waitForFunction(() => {
    const canvas=document.querySelector('.lasso-overlay');
    if(!canvas) return false;
    const pixels=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
    return pixels.some((value,i)=>i%4===3 && value>0);
  });
  assert.equal(counts().volume, beforeDraw.volume, 'Lasso preview sent GPU renders or rotated camera');
  await shot('m11-lasso-preview');
  await page.mouse.up();
  await history(1,0);
  const cut = await waitImage(full, n=>n>100, 'Remove Inside did not change rendered volume');
  await shot('m11-remove-inside');
  await page.getByRole('button',{name:'Undo Clipping',exact:true}).click();
  await history(0,1);
  const restored=await waitImage(full,n=>n<20,'Undo did not restore source image/camera');
  if(process.env.M10_SCREENSHOTS) fs.writeFileSync(path.join(process.env.M10_SCREENSHOTS,'m11-composite-undo.png'),restored);
  await page.getByRole('button',{name:'Redo Clipping',exact:true}).click();
  await history(1,0);
  await waitImage(cut,n=>n<20,'Redo did not restore the same cut');
  await page.getByRole('button',{name:'Rotate',exact:true}).click();
  await lasso.waitFor({state:'detached'});
  const rect=await region.boundingBox();
  await page.mouse.move(rect.x+rect.width*.5,rect.y+rect.height*.5);
  await page.mouse.down();
  await page.mouse.move(rect.x+rect.width*.57,rect.y+rect.height*.54,{steps:12});
  await page.mouse.up();
  await pause(400);
  await page.getByRole('button',{name:'Lasso',exact:true}).click();
  await lasso.waitFor();
  await page.getByRole('button',{name:'Remove Outside',exact:true}).click();
  await stroke([[.3,.2],[.7,.2],[.7,.8],[.3,.8],[.3,.2]]);
  await history(2,0);
  await shot('m11-multiple-angles');
  await page.getByRole('button',{name:'Reset Clipping',exact:true}).click();
  await history(0,0);
  await beginStroke([[.2,.2],[.6,.2],[.6,.7]]);
  await page.keyboard.press('Escape');
  await page.mouse.up();
  await history(0,0);
  await beginStroke([[.2,.2],[.6,.2],[.6,.7]]);
  await page.setViewportSize({width:1300,height:900});
  await page.mouse.up();
  await history(0,0);
  const beforeMip=await settleFrame();
  await page.getByRole('combobox',{name:'Chế độ 3D',exact:true}).press('Enter');
  await page.getByRole('option',{name:'MIP 3D',exact:true}).click();
  await page.getByRole('button',{name:'Remove Inside',exact:true}).click();
  await settleFrame(beforeMip);
  const mip = await image();
  if(process.env.M10_SCREENSHOTS) fs.writeFileSync(path.join(process.env.M10_SCREENSHOTS,'m11-mip-reference.png'),mip);
  await stroke([[.001,.001],[.999,.001],[.999,.999],[.001,.999],[.001,.001]]);
  await history(1,0);
  await waitImage(mip,n=>n>100,'MIP did not apply the mask');
  await page.getByRole('button',{name:'Undo Clipping',exact:true}).click();
  await history(0,1);
  const restoredMip=await waitImage(mip,n=>n<20,'MIP Undo did not restore the source');
  if(process.env.M10_SCREENSHOTS) fs.writeFileSync(path.join(process.env.M10_SCREENSHOTS,'m11-mip-undo.png'),restoredMip);
  await page.getByRole('button',{name:'Reset Clipping',exact:true}).click();
  await history(0,0);
  const after = counts();
  for(const name of ['axial','coronal','sagittal']) assert.equal(after[name],beforeDraw[name],`Lasso rendered hidden ${name}`);
  assert.equal(await page.locator('.v-alert--type-error:visible').count(),0,'Lasso reported an error');
  console.log('PASS M11 browser: DPR=2 preview, no camera motion/GPU work while drawing, Remove Inside/Outside, multi-angle cuts, Undo/Redo/Reset, Escape/resize cancel, Composite/MIP pixels, hidden MPR untouched.');
};

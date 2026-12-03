import * as T from './vendor/three/three.module.min.js';

// One GPU context renders into the card canvases, avoiding five WebGL contexts.
export function createProductCardScenes(entries) {
  const renderer = new T.WebGLRenderer({antialias:true, alpha:true, powerPreference:'low-power'});
  renderer.setPixelRatio(1);
  renderer.setClearColor(0x000000,0);
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  const resources = new Set();
  const own = object => { resources.add(object); return object; };
  const material = (color, metalness=.2, roughness=.35, extra={}) => own(new T.MeshStandardMaterial({color,metalness,roughness,...extra}));
  const black=material(0x17191d,.55,.32), rubber=material(0x090b0e,.05,.75);
  const silver=material(0xc4c8ce,.85,.24), edge=material(0x41464e,.8,.25);
  const glass=material(0x03060d,.55,.12), lens=material(0x091f39,.8,.12);
  const blue=material(0x1766bf,.35,.32), green=material(0x5dff62,.2,.3,{emissive:0x31cf48,emissiveIntensity:.6});
  const unitBox=own(new T.BoxGeometry(1,1,1));
  function mesh(parent,geometry,mat,x=0,y=0,z=0) {const m=new T.Mesh(geometry,mat);m.position.set(x,y,z);parent.add(m);return m;}
  function box(parent,w,h,d,mat,x=0,y=0,z=0){const m=mesh(parent,unitBox,mat,x,y,z);m.scale.set(w,h,d);return m;}
  function roundedGeometry(w,h,d,r=.12) {
    r=Math.min(r,w/2,h/2);const x=-w/2,y=-h/2,s=new T.Shape();
    s.moveTo(x+r,y);s.lineTo(x+w-r,y);s.quadraticCurveTo(x+w,y,x+w,y+r);s.lineTo(x+w,y+h-r);s.quadraticCurveTo(x+w,y+h,x+w-r,y+h);s.lineTo(x+r,y+h);s.quadraticCurveTo(x,y+h,x,y+h-r);s.lineTo(x,y+r);s.quadraticCurveTo(x,y,x+r,y);
    const g=own(new T.ExtrudeGeometry(s,{depth:d,bevelEnabled:true,bevelThickness:.012,bevelSize:.012,bevelSegments:2,curveSegments:10,steps:1}));g.translate(0,0,-d/2);return g;
  }
  const slab=(p,w,h,d,m,x=0,y=0,z=0,r=.12)=>mesh(p,roundedGeometry(w,h,d,r),m,x,y,z);
  function disc(p,r,d,m,x,y,z){const o=mesh(p,own(new T.CylinderGeometry(r,r,d,24)),m,x,y,z);o.rotation.x=Math.PI/2;return o;}
  function texture(draw,w=512,h=512){const c=document.createElement('canvas');c.width=w;c.height=h;draw(c.getContext('2d'),w,h);const t=own(new T.CanvasTexture(c));t.colorSpace=T.SRGBColorSpace;return t;}
  function decal(p,w,h,x,y,z,map,back=false){const m=own(new T.MeshBasicMaterial({map,transparent:true,depthWrite:false}));const o=mesh(p,own(new T.PlaneGeometry(w,h)),m,x,y,z);if(back)o.rotation.y=Math.PI;return o;}
  const apple=texture(c=>{c.fillStyle='#555960';c.save();c.translate(160,125);c.scale(8,8);c.fill(new Path2D('M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701'));c.restore();});
  const alien=texture(c=>{c.fillStyle='#65ff6e';c.beginPath();c.moveTo(256,68);c.bezierCurveTo(55,52,65,270,256,445);c.bezierCurveTo(447,270,457,52,256,68);c.fill();c.fillStyle='#101711';for(const side of [-1,1]){c.save();c.translate(256+side*75,245);c.rotate(-side*.45);c.beginPath();c.ellipse(0,0,34,67,0,0,Math.PI*2);c.fill();c.restore();}});
  function screenTexture(w,h) {
    return texture((c)=>{
      const background=c.createRadialGradient(w*.5,h*.42,0,w*.5,h*.5,Math.max(w,h)*.7);
      background.addColorStop(0,'#202622');background.addColorStop(1,'#060908');
      c.fillStyle=background;c.fillRect(0,0,w,h);
      // Match the header wordmark: heavy Arial, tight tracking and the red final dot.
      const size=Math.min(w*.25,h*.19),tracking=-size*.065,lineHeight=size*.88;
      c.font=`800 ${size}px Arial, Helvetica, sans-serif`;c.textBaseline='alphabetic';
      const measure=text=>[...text].reduce((width,char)=>width+c.measureText(char).width+tracking,0)-tracking;
      const lines=['THE','TECH','ROOM','ARG.'];
      const left=(w-Math.max(...lines.map(measure)))/2;
      const top=(h-lineHeight*3-size*.73)/2+size*.73;
      lines.forEach((line,row)=>{let x=left;for(const char of line){c.fillStyle=char==='.'?'#d52f27':'#f4f3ea';c.fillText(char,x,top+row*lineHeight);x+=c.measureText(char).width+tracking;}});
    },w,h);
  }
  // Texture aspect ratios match each display so the logo is never stretched.
  const phoneScreen=screenTexture(615,1340),tabletScreen=screenTexture(1260,890),laptopScreen=screenTexture(1300,705);

  function phone(){
    const p=new T.Group();slab(p,1.38,2.90,.12,edge,0,0,0,.13);slab(p,1.34,2.86,.035,black,0,0,-.077,.12);
    slab(p,1.32,2.82,.012,glass,0,0,.072,.12);decal(p,1.23,2.68,0,0,.101,phoneScreen);
    disc(p,.025,.008,black,0,1.29,.092);
    // Three lenses share the pill-shaped island; auxiliary sensor sits beside it.
    slab(p,.41,1.34,.065,black,.43,.65,-.13,.19);
    for(const y of [1.06,.65,.24]){disc(p,.173,.06,edge,.43,y,-.18);disc(p,.14,.063,glass,.43,y,-.195);disc(p,.081,.065,lens,.43,y,-.209);disc(p,.03,.068,glass,.43,y,-.215);}
    disc(p,.104,.04,black,-.05,.69,-.118);disc(p,.072,.045,lens,-.05,.69,-.14);disc(p,.043,.02,silver,-.05,1.06,-.11);
    const logo=texture(c=>{c.fillStyle='#93989e';c.font='500 44px Arial';c.textAlign='center';c.fillText('SAMSUNG',256,285);});decal(p,.73,.25,0,-1.03,-.099,logo,true);
    slab(p,.033,.37,.045,edge,.705,.48,0,.012);slab(p,.033,.19,.045,edge,.705,.01,0,.012);
    box(p,.22,.018,.04,black,0,-1.46,0);for(let i=0;i<5;i++)box(p,.022,.015,.035,rubber,-.43+i*.052,-1.46,0);
    return {model:p,radius:1.65,halfHeight:1.55,yaw:Math.PI+.35,tilt:-.07};
  }
  function tablet(){
    const p=new T.Group();slab(p,2.75,2.02,.075,silver,0,0,0,.12);slab(p,2.69,1.96,.008,glass,0,0,.047,.1);decal(p,2.52,1.78,0,0,.076,tabletScreen);disc(p,.022,.006,black,0,.945,.06);
    slab(p,.4,.43,.045,black,1.09,.7,-.06,.095);disc(p,.12,.045,edge,1.09,.73,-.10);disc(p,.095,.047,lens,1.09,.73,-.124);disc(p,.028,.012,silver,.99,.57,-.095);
    decal(p,.92,.92,0,0,-.05,apple,true);for(let i=0;i<3;i++)disc(p,.019,.005,edge,-.075+i*.075,-.8,-.05);
    for(let side of [-1,1])for(let i=0;i<8;i++)box(p,.012,.035,.02,black,side*1.39,.4-i*.07,0);
    slab(p,.18,.024,.04,silver,-.98,1.03,0,.01);
    return {model:p,radius:2.10,halfHeight:1.29,yaw:Math.PI+.38,tilt:.04};
  }
  function laptop(){
    const p=new T.Group();const base=slab(p,2.9,1.92,.12,black,0,-.60,.12,.09);base.rotation.x=-Math.PI/2;
    const deck=new T.Group();deck.position.set(0,-.524,.12);deck.rotation.x=-Math.PI/2;p.add(deck);
    for(let row=0;row<5;row++)for(let col=0;col<13;col++)box(deck,.16,.12,.015,rubber,-1.20+col*.2,.40-row*.18,.012);
    slab(deck,.8,.42,.005,edge,0,-.53,.012,.035);box(deck,.75,.025,.01,green,0,-.73,.019);
    for(let i=0;i<15;i++)box(deck,.115,.025,.009,edge,-1.25+i*.18,.73,.01);
    const lid=new T.Group();lid.position.set(0,-.53,-.81);lid.rotation.x=-.19;p.add(lid);
    slab(lid,2.91,1.78,.1,black,0,.9,0,.07);slab(lid,2.72,1.52,.015,glass,0,.92,.06,.025);decal(lid,2.60,1.41,0,.92,.09,laptopScreen);
    decal(lid,.48,.55,0,.95,-.064,alien,true);disc(lid,.014,.006,edge,0,1.73,.065);
    for(let side of [-1,1]){for(let i=0;i<9;i++)box(p,.026,.025,.09,rubber,side*1.465,-.60,-.55+i*.065);box(p,.03,.044,.17,silver,side*1.465,-.59,.4);}
    box(p,2.3,.015,.025,green,0,-.64,-.865);
    return {model:p,radius:1.94,halfHeight:1.4,yaw:Math.PI-.5,tilt:.13};
  }
  function controller(){
    const p=new T.Group();const shape=new T.Shape();
    // Sculpted shoulders and tapered grips, with a separate rear shell and seam.
    shape.moveTo(-1.08,.62);shape.bezierCurveTo(-1.38,.61,-1.46,.30,-1.50,-.10);
    shape.bezierCurveTo(-1.54,-.48,-1.63,-.91,-1.36,-.98);
    shape.bezierCurveTo(-1.13,-1.06,-.98,-.68,-.80,-.41);
    shape.bezierCurveTo(-.62,-.17,-.45,-.26,0,-.28);
    shape.bezierCurveTo(.45,-.26,.62,-.17,.80,-.41);
    shape.bezierCurveTo(.98,-.68,1.13,-1.06,1.36,-.98);
    shape.bezierCurveTo(1.63,-.91,1.54,-.48,1.50,-.10);
    shape.bezierCurveTo(1.46,.30,1.38,.61,1.08,.62);
    shape.bezierCurveTo(.73,.71,.49,.58,0,.58);
    shape.bezierCurveTo(-.49,.58,-.73,.71,-1.08,.62);shape.closePath();
    const shell=(depth,bevel)=>{const g=own(new T.ExtrudeGeometry(shape,{depth,bevelEnabled:true,bevelThickness:bevel,bevelSize:.065,bevelSegments:6,curveSegments:24,steps:1}));g.translate(0,0,-depth/2);return g;};
    mesh(p,shell(.10,.085),black,0,0,-.13);
    mesh(p,shell(.11,.10),blue,0,0,.105);
    const core=new T.Shape();core.moveTo(-.66,.62);core.lineTo(.66,.62);core.lineTo(.53,.12);core.bezierCurveTo(.9,-.18,.75,-.45,.43,-.47);core.lineTo(-.43,-.47);core.bezierCurveTo(-.75,-.45,-.9,-.18,-.53,.12);core.closePath();const cg=own(new T.ExtrudeGeometry(core,{depth:.015,bevelEnabled:false,curveSegments:14}));mesh(p,cg,rubber,0,0,.26);
    slab(p,1.02,.45,.024,black,0,.39,.29,.08);
    const glow=material(0x61bbff,.3,.3,{emissive:0x298cfa,emissiveIntensity:1});box(p,.027,.38,.012,glow,-.53,.36,.29);box(p,.027,.38,.012,glow,.53,.36,.29);
    for(let side of [-1,1]){disc(p,.215,.08,black,side*.44,-.22,.31);disc(p,.15,.1,rubber,side*.44,-.22,.38);mesh(p,own(new T.TorusGeometry(.155,.013,6,32)),edge,side*.44,-.22,.44);slab(p,.53,.20,.22,rubber,side*.96,.72,-.08,.07);slab(p,.43,.16,.15,black,side*.97,.63,-.25,.065);}
    // Four separated directional buttons and concave-looking rubber thumb caps.
    for(const [dx,dy] of [[0,.115],[0,-.115],[-.115,0],[.115,0]])slab(p,.105,.105,.055,black,-1+dx,.28+dy,.30,.025);
    for(const side of [-1,1]){
      disc(p,.12,.008,rubber,side*.44,-.22,.435);
      slab(p,.045,.12,.028,edge,side*.64,.42,.29,.018);
      for(let i=0;i<16;i++){const angle=i*Math.PI/8;disc(p,.007,.004,edge,side*.44+Math.cos(angle)*.138,-.22+Math.sin(angle)*.138,.444);}
    }
    for(const [x,y,symbol,color] of [[1,.47,'△','#7cdfc4'],[1.2,.27,'○','#ed94a6'],[1,.07,'×','#a7bcf8'],[.8,.27,'□','#d3a8ed']]){
      disc(p,.089,.045,black,x,y,.29);const t=texture(c=>{c.font='280px Arial';c.fillStyle=color;c.textAlign='center';c.textBaseline='middle';c.fillText(symbol,256,260);});decal(p,.13,.13,x,y,.316,t);
    }
    for(let i=0;i<5;i++)disc(p,.012,.012,edge,-.1+i*.05,.07,.285);disc(p,.045,.025,edge,0,-.20,.3);box(p,.13,.033,.012,edge,0,-.37,.27);
    box(p,.18,.035,.012,glass,0,.565,-.22);slab(p,.9,.55,.012,black,0,.0,-.274,.1);
    p.scale.setScalar(.82);
    return {model:p,radius:1.83,halfHeight:1.23,yaw:-.25,tilt:.14};
  }
  function headphones(){
    const p=new T.Group();
    // Glossy black rear shells: a dim photo reflection, sampled by view-space normal
    // (matcap-style) so it bends over the dome and slides as the model turns.
    const reflection=own(new T.TextureLoader().load('/category-backgrounds/reflejo-auriculares.jpg'));reflection.colorSpace=T.SRGBColorSpace;
    const shell=material(0x0b0c0e,.25,.18);
    shell.onBeforeCompile=shader=>{
      shader.uniforms.uReflection={value:reflection};
      shader.fragmentShader='uniform sampler2D uReflection;\n'+shader.fragmentShader.replace('#include <opaque_fragment>',
        `{vec3 viewDir=normalize(vViewPosition);vec3 rx=normalize(vec3(viewDir.z,0.0,-viewDir.x));vec3 ry=cross(viewDir,rx);
        vec2 ruv=vec2(dot(rx,normal),dot(ry,normal))*.495+.5;float facing=max(dot(normal,viewDir),0.0);
        outgoingLight+=texture2D(uReflection,ruv).rgb*vec3(.85,.9,1.0)*(.06+.10*(1.0-facing));}
        #include <opaque_fragment>`);
    };
    // Two stainless rails support the breathable canopy and telescoping stems.
    const arc=[];for(let i=0;i<=36;i++){const a=Math.PI*i/36;arc.push(new T.Vector3(Math.cos(a)*.92,.35+Math.sin(a)*1.25,0));}
    for(const z of [-.15,.15]){const points=arc.map(v=>new T.Vector3(v.x,v.y,z));mesh(p,own(new T.TubeGeometry(new T.CatmullRomCurve3(points),40,.038,8,false)),edge);}
    const band=new T.Shape();band.absellipse(0,.35,.9,1.25,0,Math.PI,false,0);band.absellipse(0,.35,.79,1.12,Math.PI,0,true,0);band.closePath();const bg=own(new T.ExtrudeGeometry(band,{depth:.28,bevelEnabled:false,curveSegments:30}));bg.translate(0,0,-.14);mesh(p,bg,rubber);
    const canopy=material(0x272a30,.12,.85);for(let i=1;i<20;i++){const a=Math.PI*i/20;const rib=box(p,.028,.03,.29,canopy,Math.cos(a)*.846,.35+Math.sin(a)*1.185,0);rib.rotation.z=a-Math.PI/2;}
    for(const side of [-1,1]){
      const cup=new T.Group();cup.position.set(side*.93,-.29,0);cup.rotation.z=side*.12;p.add(cup);
      cup.rotation.y=side*.16;
      // Round spun-metal ear cups, a softly domed back and padded circular cushions.
      const dome=mesh(cup,own(new T.SphereGeometry(.49,40,24)),shell,0,0,-.045);dome.scale.z=.40;
      disc(cup,.474,.13,edge,0,0,.015);
      disc(cup,.459,.13,black,0,0,.04);
      const cushion=mesh(cup,own(new T.TorusGeometry(.362,.103,16,48)),rubber,0,0,.17);cushion.scale.z=.86;
      disc(cup,.279,.028,rubber,0,0,.155);
      const weave=texture((c,w,h)=>{c.fillStyle='#101216';c.fillRect(0,0,w,h);c.strokeStyle='#32353a';c.lineWidth=2;for(let i=0;i<w;i+=12){c.beginPath();c.moveTo(i,0);c.lineTo(i,h);c.stroke();c.beginPath();c.moveTo(0,i);c.lineTo(w,i);c.stroke();}});
      const grille=own(new T.MeshStandardMaterial({map:weave,roughness:.95,metalness:0}));
      mesh(cup,own(new T.CircleGeometry(.266,48)),grille,0,0,.175);
      mesh(cup,own(new T.TorusGeometry(.465,.009,8,48)),edge,0,0,-.08);
      box(p,.055,.55,.065,silver,side*.92,.42,0);
      slab(cup,.13,.25,.11,edge,0,.42,-.01,.06);
      disc(cup,.022,.014,rubber,side*.22,-.34,-.18);
      if(side===1){const crown=mesh(cup,own(new T.CylinderGeometry(.055,.055,.045,32)),edge,.19,.445,0);crown.rotation.z=-.35;slab(cup,.12,.025,.065,edge,-.12,.478,0,.012);}

    }
    p.position.y=-.30;
    return {model:p,radius:1.5,halfHeight:1.40,yaw:-.35,tilt:-.04};
  }
  // Magnifier: the lens samples the card's own backdrop photo, aligned to where
  // it sits behind the canvas, so the glass magnifies and bulges the real scene.
  function magnifier(entry){
    const p=new T.Group();const R=.95;
    const lensGroup=new T.Group();p.add(lensGroup);
    mesh(lensGroup,own(new T.TorusGeometry(R+.02,.085,20,72)),silver);
    mesh(lensGroup,own(new T.TorusGeometry(R-.045,.022,10,72)),edge,0,0,.06);
    const backdrop=entry.card.querySelector('.ttra-category-backdrop');
    const map=own(new T.TextureLoader().load(backdrop.currentSrc||backdrop.src,()=>{uniforms.uReady.value=1;}));
    map.colorSpace=T.SRGBColorSpace;
    const uniforms={uMap:{value:map},uMapSize:{value:new T.Vector2(backdrop.naturalWidth||1200,backdrop.naturalHeight||800)},uReady:{value:0},
      uCanvas:{value:new T.Vector4()},uImg:{value:new T.Vector4()},uCard:{value:new T.Vector4()},uBuffer:{value:new T.Vector2(1,1)},
      uCenter:{value:new T.Vector2()},uRadius:{value:1},uZoom:{value:1.45}};
    const glassMat=own(new T.ShaderMaterial({uniforms,
      vertexShader:`varying vec3 vN;varying vec3 vV;void main(){vec4 mv=modelViewMatrix*vec4(position,1.0);vN=normalize(normalMatrix*normal);vV=mv.xyz;gl_Position=projectionMatrix*mv;}`,
      fragmentShader:`uniform sampler2D uMap;uniform vec2 uMapSize;uniform float uReady;uniform vec4 uCanvas;uniform vec4 uImg;uniform vec4 uCard;uniform vec2 uBuffer;uniform vec2 uCenter;uniform float uRadius;uniform float uZoom;varying vec3 vN;varying vec3 vV;
      vec2 coverUV(vec2 s){float k=max(uImg.z/uMapSize.x,uImg.w/uMapSize.y);vec2 d=uMapSize*k;vec2 o=uImg.xy+uImg.zw*.5-d*.5;vec2 uv=(s-o)/d;return vec2(uv.x,1.0-uv.y);}
      void main(){
        vec2 P=vec2(uCanvas.x+gl_FragCoord.x/uBuffer.x*uCanvas.z,uCanvas.y+(1.0-gl_FragCoord.y/uBuffer.y)*uCanvas.w);
        vec2 d=P-uCenter;float r=clamp(length(d)/uRadius,0.0,1.0);
        float z=uZoom*(1.0+.28*(1.0-r*r));
        vec3 c=vec3(texture2D(uMap,coverUV(uCenter+d/(z*.982))).r,texture2D(uMap,coverUV(uCenter+d/z)).g,texture2D(uMap,coverUV(uCenter+d/(z*1.018))).b);
        float g=dot(c,vec3(.2126,.7152,.0722));c=mix(vec3(g),c,.8);
        float t=clamp((P.y-uCard.y)/uCard.w,0.0,1.0);float a=t<.55?mix(.149,.251,t/.55):mix(.251,.863,(t-.55)/.45);
        c=mix(c,vec3(.0018,.0033,.0052),a);
        c=mix(vec3(.012,.015,.02),c,uReady)*vec3(.97,.99,1.0);
        c*=mix(1.0,.7,smoothstep(.78,1.0,r));
        vec3 N=normalize(vN);vec3 V=normalize(-vV);
        float f=pow(1.0-max(dot(N,V),0.0),3.0);c=mix(c,vec3(.75,.82,.9),f*.45);
        vec3 H=normalize(normalize(vec3(-.55,.65,.75))+V);c+=vec3(1.0)*pow(max(dot(N,H),0.0),120.0)*.9+vec3(.9,.95,1.0)*pow(max(dot(N,H),0.0),14.0)*.06;
        gl_FragColor=vec4(c,1.0);
        #include <colorspace_fragment>
      }`}));
    // Shallow convex cap: the curved normals give the rim fresnel and highlights.
    const theta=.36,sphere=R/Math.sin(theta);
    const cap=mesh(lensGroup,own(new T.SphereGeometry(sphere,56,14,0,Math.PI*2,0,theta)),glassMat,0,0,-sphere*Math.cos(theta)+.02);
    cap.rotation.x=Math.PI/2;
    const wood=texture((c,w,h)=>{
      const base=c.createLinearGradient(0,0,w,0);base.addColorStop(0,'#b98a55');base.addColorStop(.5,'#d2a874');base.addColorStop(1,'#b3834e');
      c.fillStyle=base;c.fillRect(0,0,w,h);let seed=7;const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647;
      for(let i=0;i<70;i++){const x0=rnd()*w,amp=4+rnd()*10,freq=.004+rnd()*.01,ph=rnd()*6;c.strokeStyle=`rgba(${120+rnd()*40|0},${80+rnd()*30|0},${40+rnd()*20|0},${.12+rnd()*.28})`;c.lineWidth=.6+rnd()*2.2;c.beginPath();for(let y=0;y<=h;y+=8){const x=x0+Math.sin(y*freq+ph)*amp;y?c.lineTo(x,y):c.moveTo(x,y);}c.stroke();}
    },512,1024);
    const woodMat=own(new T.MeshStandardMaterial({map:wood,roughness:.62,metalness:0}));
    const arm=new T.Group();arm.rotation.z=Math.PI/4;p.add(arm);
    const neck=R+.06;
    mesh(arm,own(new T.CylinderGeometry(.075,.085,.12,20)),silver,0,-neck-.06,0);
    mesh(arm,own(new T.CylinderGeometry(.1,.1,.3,24)),silver,0,-neck-.27,0);
    for(const y of [-neck-.13,-neck-.41]){const ring=mesh(arm,own(new T.TorusGeometry(.104,.016,8,24)),edge,0,y,0);ring.rotation.x=Math.PI/2;}
    const profile=[[.09,0],[.11,-.12],[.125,-.35],[.117,-.75],[.13,-1.1],[.142,-1.32],[.132,-1.45],[.096,-1.53],[.04,-1.57],[.001,-1.575]].map(([x,y])=>new T.Vector2(x,y));
    mesh(arm,own(new T.LatheGeometry(profile,40)),woodMat,0,-neck-.42,0);
    p.children.forEach(child=>child.position.add(new T.Vector3(-.66,.66,0)));
    const center=new T.Vector3(),rim=new T.Vector3(),ndc=new T.Vector3();
    let hover=0;
    return {model:p,radius:1.78,halfHeight:1.78,yaw:0,tilt:0,
      animate(time,view){
        hover+=((view.card.matches(':hover, :focus-visible')?1:0)-hover)*.16;
        p.rotation.set(.1+Math.sin(time*.7)*.07,-.18+Math.sin(time*.45)*.3,Math.sin(time*.35)*.05);
        p.position.y=Math.sin(time*.9)*.05;p.scale.setScalar(1+.08*hover);
        uniforms.uZoom.value=1.45+.3*hover;
      },
      beforeRender(view,w,h){
        const px=(v,rect)=>{ndc.copy(v).project(view.camera);return [rect.left+(ndc.x*.5+.5)*rect.width,rect.top+(.5-ndc.y*.5)*rect.height];};
        const cr=view.canvas.getBoundingClientRect(),ir=backdrop.getBoundingClientRect(),kr=view.card.getBoundingClientRect();
        p.updateMatrixWorld(true);view.camera.updateMatrixWorld();
        lensGroup.getWorldPosition(center);rim.set(R,0,0);lensGroup.localToWorld(rim);
        const [cx,cy]=px(center,cr),[rx,ry]=px(rim,cr);
        uniforms.uCenter.value.set(cx,cy);uniforms.uRadius.value=Math.hypot(rx-cx,ry-cy)||1;
        uniforms.uCanvas.value.set(cr.left,cr.top,cr.width,cr.height);uniforms.uImg.value.set(ir.left,ir.top,ir.width,ir.height);
        uniforms.uCard.value.set(kr.left,kr.top,kr.width,kr.height);uniforms.uBuffer.value.set(w,h);
        if(backdrop.naturalWidth)uniforms.uMapSize.value.set(backdrop.naturalWidth,backdrop.naturalHeight);
      }};
  }
  // Licuadora: vaso de vidrio con batido, base oscura con perilla y aspas que giran.
  function blender(){
    const p=new T.Group();
    const lathe=(pts,mat,seg=48)=>mesh(p,own(new T.LatheGeometry(pts.map(([x,y])=>new T.Vector2(x,y)),seg)),mat);
    const plastic=material(0x1c1f24,.35,.32), cap=material(0x2a2e35,.4,.3);
    const jarGlass=own(new T.MeshStandardMaterial({color:0xcfe6ee,metalness:0,roughness:.06,transparent:true,opacity:.26,side:T.DoubleSide,depthWrite:false}));
    const smoothie=material(0xe0405f,.05,.45);
    // Base: cuerpo troncocónico, anillo plateado arriba y perilla al frente.
    lathe([[0,-1.45],[.80,-1.45],[.86,-1.38],[.80,-.98],[.70,-.86],[0,-.86]],plastic);
    lathe([[.62,-.87],[.66,-.87],[.66,-.80],[.62,-.80]],silver);
    mesh(p,own(new T.CylinderGeometry(.12,.12,.05,24)),silver,0,-1.14,.84).rotation.x=Math.PI/2;
    mesh(p,own(new T.CylinderGeometry(.085,.085,.07,24)),edge,0,-1.14,.86).rotation.x=Math.PI/2;
    for(const x of [-.34,.34])mesh(p,own(new T.CylinderGeometry(.05,.05,.04,16)),green,x,-1.14,.84).rotation.x=Math.PI/2;
    const logo=texture(c=>{c.fillStyle='#e8e6dc';c.font='800 150px Arial';c.textAlign='center';c.textBaseline='middle';c.fillText('TTR',230,260);c.fillStyle='#d52f27';c.fillText('.',398,260);},512,512);
    decal(p,.5,.5,0,-1.36,.866,logo);
    // Vaso: se ensancha hacia arriba; el batido llega a la mitad.
    lathe([[.40,-.80],[.52,-.80],[.66,.20],[.76,1.20],[.73,1.22],[.50,-.74],[.40,-.74]],jarGlass);
    lathe([[0,-.74],[.50,-.74],[.60,-.10],[.66,.30],[0,.30]],smoothie);
    // Tapa y tapón.
    lathe([[0,1.20],[.79,1.20],[.79,1.28],[.55,1.34],[0,1.34]],cap);
    mesh(p,own(new T.CylinderGeometry(.22,.26,.14,24)),plastic,0,1.40,0);
    // Asa curva del lado derecho.
    const asa=new T.CatmullRomCurve3([[.74,1.00,0],[1.12,.86,0],[1.20,.30,0],[1.02,-.34,0],[.60,-.52,0]].map(v=>new T.Vector3(...v)));
    mesh(p,own(new T.TubeGeometry(asa,40,.07,10,false)),plastic);
    // Conjunto de aspas: gira rápido dentro del vaso.
    const blades=new T.Group();blades.position.set(0,-.62,0);p.add(blades);
    mesh(blades,own(new T.CylinderGeometry(.06,.07,.2,16)),silver,0,.02,0);
    for(let i=0;i<4;i++){const b=box(blades,.46,.015,.1,silver,0,.1,0);b.rotation.y=i*Math.PI/2;b.position.set(Math.cos(i*Math.PI/2)*.2,.1+(i%2?.05:-.01),Math.sin(i*Math.PI/2)*-.2);b.rotation.z=i%2?.35:-.35;}
    p.position.y=.06;p.scale.setScalar(.8); // 20% más chica que el encuadre base
    return {model:p,radius:1.35,halfHeight:1.45,yaw:-.55,tilt:.06,
      animate(time){p.rotation.set(this.tilt,this.yaw+time*.34,0);blades.rotation.y=time*9;}};
  }
  // Remera negra: silueta extruida con volumen suave, cuello acanalado y el logo en el pecho.
  function tshirt(entry) {
    const p=new T.Group();
    const s=new T.Shape();
    s.moveTo(-.30,.86);
    s.lineTo(-.66,.78);s.lineTo(-1.12,.34);s.lineTo(-.93,.08);s.lineTo(-.68,.26);
    s.lineTo(-.68,-.92);s.lineTo(.68,-.92);s.lineTo(.68,.26);
    s.lineTo(.93,.08);s.lineTo(1.12,.34);s.lineTo(.66,.78);s.lineTo(.30,.86);
    s.quadraticCurveTo(.0,.50,-.30,.86);
    const geo=own(new T.ExtrudeGeometry(s,{depth:.10,bevelEnabled:true,bevelThickness:.07,bevelSize:.05,bevelSegments:4,curveSegments:24}));
    geo.translate(0,0,-.05);
    const pos=geo.attributes.position;
    for(let i=0;i<pos.count;i++){ // panza leve: el centro se infla, los bordes no
      const x=pos.getX(i),y=pos.getY(i),z=pos.getZ(i);
      const k=Math.max(0,1-(x*x/1.2+Math.pow(y+.05,2)/1.7));
      pos.setZ(i,z+Math.sign(z)*.09*k);
    }
    geo.computeVertexNormals();
    const cloth=own(new T.MeshPhysicalMaterial({color:0x0c0c0e,roughness:.92,metalness:0,sheen:1,sheenRoughness:.6,sheenColor:new T.Color(0x3a3a40)}));
    mesh(p,geo,cloth);
    // Cuello: cinta acanalada siguiendo el escote.
    const neck=new T.QuadraticBezierCurve3(new T.Vector3(-.30,.86,.08),new T.Vector3(0,.50,.14),new T.Vector3(.30,.86,.08));
    mesh(p,own(new T.TubeGeometry(neck,24,.035,8,false)),cloth);
    const neckBack=new T.QuadraticBezierCurve3(new T.Vector3(-.30,.86,-.08),new T.Vector3(0,.50,-.14),new T.Vector3(.30,.86,-.08));
    mesh(p,own(new T.TubeGeometry(neckBack,24,.035,8,false)),cloth);
    // Logo THE TECH ROOM ARG. en el pecho (estampa blanca sobre negro).
    const logo=texture((c,w,h)=>{
      c.clearRect(0,0,w,h);c.fillStyle='#f4f4f0';c.textAlign='center';c.textBaseline='middle';
      c.font='900 '+Math.round(h*.2)+'px Arial, Helvetica, sans-serif';
      ['THE','TECH','ROOM'].forEach((t,i)=>c.fillText(t,w/2,h*(.18+i*.2)));
      c.fillText('ARG',w/2-h*.03,h*.78);c.fillStyle='#ff6b5e';c.fillText('.',w/2+h*.27,h*.78);
    });
    const print=own(new T.MeshStandardMaterial({map:logo,transparent:true,roughness:.8,metalness:0,depthWrite:false}));
    const plano=own(new T.PlaneGeometry(.52,.52));
    mesh(p,plano,print,0,.18,.22);
    p.position.y=.02;p.scale.setScalar(.98);
    return {model:p,radius:1.38,halfHeight:1.12,yaw:-.45,tilt:.02};
  }
  const makers={phone,tablet,laptop,controller,blender,headphones,magnifier,tshirt};
  // Neutral studio reflections keep dark finishes legible through the full turn.
  const studio=new T.Scene();studio.background=new T.Color(0x646970);
  const studioMaterial=new T.MeshBasicMaterial({color:0xffffff});const studioGeometry=new T.PlaneGeometry(4,7);
  for(const [x,y,z] of [[-4,2,2],[4,3,0],[0,3,-5]]){const m=new T.Mesh(studioGeometry,studioMaterial);m.position.set(x,y,z);m.lookAt(0,0,0);studio.add(m);}
  const pmrem=new T.PMREMGenerator(renderer);const environment=pmrem.fromScene(studio,.08);pmrem.dispose();studioMaterial.dispose();studioGeometry.dispose();
  const views=entries.map(entry=>{
    const scene=new T.Scene();scene.environment=environment.texture;
    scene.add(new T.HemisphereLight(0xffffff,0x55534c,2.5));
    for(const [x,y,z,power] of [[-3,4,5,4],[4,1,-3,3],[0,-2,4,1]]){const l=new T.DirectionalLight(0xffffff,power);l.position.set(x,y,z);scene.add(l);}
    const product=makers[entry.kind](entry);scene.add(product.model);
    return {...entry,...product,scene,camera:new T.PerspectiveCamera(32,1,.1,50),context:entry.canvas.getContext('2d')};
  });
  // Velocidad de giro de los modelos 3D de las cards (1 = la original).
  const VELOCIDAD_GIRO=1.15;
  function render(view,time=0) {
    time*=VELOCIDAD_GIRO;
    const width=view.canvas.clientWidth,height=view.canvas.clientHeight;if(!width||!height)return;
    const dpr=Math.min(devicePixelRatio,1.4);const w=Math.round(width*dpr),h=Math.round(height*dpr);
    if(view.canvas.width!==w||view.canvas.height!==h){view.canvas.width=w;view.canvas.height=h;}
    renderer.setSize(w,h,false);view.camera.aspect=width/height;
    const halfFov=T.MathUtils.degToRad(16);
    const distance=Math.max(view.halfHeight,view.radius/view.camera.aspect)/Math.tan(halfFov)*1.14+.18;
    view.camera.position.set(0,.18,distance);view.camera.lookAt(0,.05,0);view.camera.updateProjectionMatrix();
    if(view.animate)view.animate(time,view);else view.model.rotation.set(view.tilt,view.yaw+time*.34,view.kind==='phone'?-.10:0);
    view.beforeRender?.(view,w,h);
    renderer.render(view.scene,view.camera);view.context.clearRect(0,0,w,h);view.context.drawImage(renderer.domElement,0,0);
    view.card.classList.add('ttra-3d-ready');
  }
  return {views,render,contextCanvas:renderer.domElement,dispose(){resources.forEach(r=>r.dispose());environment.dispose();renderer.dispose();renderer.forceContextLoss();}};
}

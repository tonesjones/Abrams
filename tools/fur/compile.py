"""Step 4: write the donor and materials that `build_skin.py --skin fur` splices.

pip install numpy scipy pillow etcpak keyvalues3 meshoptimizer
"""
import sys;from pathlib import Path;ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tools/SpliceHost')]
import sys,copy,ctypes,struct,zlib;
import numpy as np,etcpak,keyvalues3 as kv3;from PIL import Image;from pathlib import Path
import build_skin as B,repair_mesh as R;from resource_io import *;from clips import Abrams;from refine import refine
S=str(ROOT/'model_work/fur/work')+'/';OUT=ROOT/'model_work/fur';DIR='models/heroes_wip/abrams/materials/'
A=B.read_vpk(B.TEMPLATES);tpl=lambda F,e:F[next(x for x in F if x.endswith(e))]()
assets={}
FAR_WIDTH=4.6  # inches; the widest a tuft is drawn to make up for the ones left out far away
def res(raw):
    p=S+'tmp.bin';open(p,'wb').write(raw);return read_resource(p)
def raw_of(ver,b):
    p=S+'tmp.bin';write_resource(p,ver,b);return open(p,'rb').read()
def vtex(name,template,levels):
    """levels: 2048..4 RGBA uint8 images; same size and format as the template."""
    enc=[etcpak.compress_bc7(np.ascontiguousarray(l).tobytes(),l.shape[1],l.shape[0]) for l in levels]
    size=struct.unpack_from('<I',template)[0];assert sum(map(len,enc))==len(template)-size,(sum(map(len,enc)),len(template)-size)
    ver,b=res(template[:size])[1:];i=next(k for k,x in enumerate(b) if x.typ==b'DATA');d=bytearray(b[i].data)
    struct.pack_into('<4f',d,4,*(levels[-1].reshape(-1,4).mean(0)/255));d[-1024:]=enc[6];assert len(enc[6])==1024   # 32x32 fallback
    head=bytearray(template[:size]);p=bytes(template[:size]).index(b[i].data);head[p:p+len(d)]=d;assets[DIR+name+'.vtex_c']=bytes(head)+b''.join(enc[::-1])
def pyramid(img,fix=lambda a:a):
    out=[]
    a=img.astype(float)
    while a.shape[0]>=4:
        out.append(fix(a));a=a.reshape(a.shape[0]//2,2,a.shape[1]//2,2,-1).mean((1,3))
    return out[:10]
def color(name,f):
    c=np.asarray(Image.open(S+f).convert('RGB')).astype(float)/255;l=np.where(c<=.04045,c/12.92,((c+.055)/1.055)**2.4)
    def fix(a):s=np.where(a<=.0031308,a*12.92,1.055*np.maximum(a,1e-9)**(1/2.4)-.055);return np.dstack([(s*255).round().clip(0,255),np.zeros(a.shape[:2])]).astype('u1')
    vtex(name,tpl(A,'donor_body_png_8bbbaa17.vtex_c'),pyramid(l,fix))
def normal(name,f,rough,strength=.8):
    n=np.asarray(Image.open(f).convert('RGB').resize((2048,2048))).astype(float)/127.5-1;x,y=n[...,0]*strength,-n[...,1]*strength;z=np.sqrt(np.clip(1-x*x-y*y,.04,1))
    def fix(a):
        a=a/np.abs(a).sum(2,keepdims=True);return (np.dstack([(a[...,0]+a[...,1]+1.00392)/2,(a[...,0]-a[...,1]+1.00392)/2,np.full(a.shape[:2],rough),np.ones(a.shape[:2])])*255).round().clip(0,255).astype('u1')
    vtex(name,tpl(A,'donor_body_normal_png_138a7f39.vtex_c'),pyramid(np.dstack([x,y,z]),fix))
def vmat(name,col,nrm,rough,two=False):
    ver,b=res(tpl(A,'donor_body.vmat_c'))[1:];i=next(k for k,x in enumerate(b) if x.typ==b'DATA');d=kv3_read_block(b[i].data).value;d['m_materialName']=DIR+name+'.vmat'
    if two:d['m_intParams'].insert(0,{'m_name':'F_RENDER_BACKFACES','m_nValue':1})
    new={'g_tColor':col,'g_tNormalRoughness':nrm,'g_tAmbientOcclusion':'sully_fur_ao'}
    for t in d['m_textureParams']:
        if t['m_name'] in new:t['m_pValue'].value=DIR+new[t['m_name']]+'.vtex'
    for v in d['m_vectorParams']:
        if v['m_name']=='TextureRoughness1':v['m_value']=[rough]*3+[0.]
    refs=[t['m_pValue'].value for t in d['m_textureParams']];rl=[(B.resource_id(x),x) for x in dict.fromkeys(map(str,refs))]
    for k,x in enumerate(b):
        if x.typ==b'DATA':b[k]=Block(b'DATA',kv3_write_block(d))
        if x.typ==b'RERL':
            for r,n in B.references(x.data):assert r==B.resource_id(n)
            b[k]=Block(b'RERL',B.pack_references(rl))
    assets[DIR+name+'.vmat_c']=raw_of(ver,b)
def enc_index(F):
    I=F.astype('<u4').reshape(-1);R.lib.meshopt_encodeIndexBufferBound.restype=R.lib.meshopt_encodeIndexBuffer.restype=ctypes.c_size_t
    R.lib.meshopt_encodeIndexVersion(ctypes.c_int(1));n=R.lib.meshopt_encodeIndexBufferBound(ctypes.c_size_t(len(I)),ctypes.c_size_t(int(I.max())+1));o=(ctypes.c_ubyte*n)()
    z=R.lib.meshopt_encodeIndexBuffer(o,ctypes.c_size_t(n),(ctypes.c_uint*len(I)).from_buffer_copy(I.tobytes()),ctypes.c_size_t(len(I)));assert z;return bytes(o[:z])
def pack(P,N,B_,W,U,F,local):
    N=N/np.linalg.norm(N,axis=1,keepdims=True)
    c=P[F];e1,e2=c[:,1]-c[:,0],c[:,2]-c[:,0];a,b=U[F[:,1]]-U[F[:,0]],U[F[:,2]]-U[F[:,0]];det=a[:,0]*b[:,1]-b[:,0]*a[:,1];ft=(e1*b[:,1:]-e2*a[:,1:])*np.sign(det)[:,None];T=np.zeros_like(P);s=np.zeros(len(P))
    for k in range(3):np.add.at(T,F[:,k],ft);np.add.at(s,F[:,k],det)
    T-=N*(T*N).sum(1,keepdims=True);l=np.linalg.norm(T,axis=1);alt=np.cross(N,np.where(abs(N[:,2:])<.9,[[0,0,1.]],[[1.,0,0]]));alt/=np.linalg.norm(alt,axis=1,keepdims=True);T=np.where((l>1e-9)[:,None],T/np.maximum(l,1e-12)[:,None],alt)
    q=np.floor(W/W.sum(1,keepdims=True)*255).astype(int);q[np.arange(len(q)),W.argmax(1)]+=255-q.sum(1);v=np.zeros((len(P),28),'u1')
    v[:,:12]=P.astype('<f4').view('u1');v[:,12:16]=(U.astype('<f2') if abs(U).max()>1 else (U*32767).round().astype('<i2')).copy().view('u1');v[:,16:20]=R.pack_frames(N,T,(s>0).astype(np.int64)).astype('<u4')[:,None].view('u1');v[:,20:24]=np.where(q>0,local[B_],0);v[:,24:28]=q
    return P,v,float(np.sqrt(np.linalg.norm(np.cross(e1,e2),axis=1).sum()/max(np.abs(det).sum(),1e-9)))
def write_donor(guns,skin,detail,fur,horns,models=None):
    """Write the donor from refined meshes: [position, normal, bones, weights, uv, faces] in inches, x forward.
    `models` replaces the usual distance models with a ready list of (name, stock meshes, parts); see studio.py."""
    names=Abrams().names
    stock=read_resource(B.STOCK)[2];sk=B.block_value(stock,b'DATA')['m_modelSkeleton'];base=read_resource(R.BASELINE);bc=next(m for m in B.block_value(base[2],b'CTRL')['embedded_meshes'] if m['m_Name']=='abrams_model');bm=kv3_read_block(base[2][bc['m_nDataBlock']].data).value
    known={str(b['m_boneName']):b for m in B.block_value(stock,b'CTRL')['embedded_meshes'][:4] for b in kv3_read_block(stock[m['m_nDataBlock']].data).value['m_skeleton']['m_bones']}
    fv=read_resource(R.BASELINE)[2][bc['m_vertexBuffers'][0]['m_nBlockIndex']].data[0]
    P,N,Bi,W,U,F=fur;nc=len(P)//9;rng=np.random.default_rng(5);order=rng.permutation(nc)
    def furlod(frac,wide):
        c=np.sort(order[:int(nc*frac)]);v=(c[:,None]*9+np.arange(9)).reshape(-1);p=P[v].reshape(-1,9,3)
        if wide>1:
            r=p[:,:2].mean(1);ax=p[:,1]-p[:,0];size=np.linalg.norm(ax,axis=1,keepdims=True)+1e-9;ax/=size
            more=np.clip(FAR_WIDTH/size,1,wide)-1  # already wide tufts would turn into plates
            p=p+((p-r[:,None])*ax[:,None]).sum(2,keepdims=True)*ax[:,None]*more[:,None]
        f=F.reshape(-1,7,3)[c]-(c*9)[:,None,None]+(np.arange(len(c))*9)[:,None,None];return p.reshape(-1,3),N[v],Bi[v],W[v],U[v],f.reshape(-1,3)
    def chunks(m,lim=7000):
        p,n,b,w,u,f=m;nc=len(p)//9
        for a in range(0,nc,lim):
            z=min(nc,a+lim);yield p[a*9:z*9],n[a*9:z*9],b[a*9:z*9],w[a*9:z*9],u[a*9:z*9],f[a*7:z*7]-a*9
    out,meshes=[],[]
    def add(t,d):out.append(Block(t,d));return len(out)-1
    def emit(name,hosts,parts):
        used=sorted({int(x) for _,m in parts for x in np.unique(m[2][m[3]>0])});local=np.zeros(len(names),int);local[used]=range(len(used));assert len(used)<256
        ctrl=copy.deepcopy(bc);ctrl['m_Name']=name;md=copy.deepcopy(bm);o=md['m_sceneObjects'][0];call=o['m_drawCalls'][0];o['m_drawCalls']=[];vbs,ibs=[],[];allP=[];allB=[]
        for k,(mat,m) in enumerate(parts):
            p,v,den=pack(*m,local);f=m[5]
            assert len(p)<65536;c=copy.deepcopy(call);c['m_flUvDensity']=den;c['m_nVertexCount']=len(p);c['m_nIndexCount']=f.size;c['m_indexBuffer']['m_hBuffer']=k;c['m_vertexBuffers'][0]['m_hBuffer']=k;c['m_material'].value=DIR+mat+'.vmat';o['m_drawCalls'].append(c)
            x=copy.deepcopy(ctrl['m_vertexBuffers'][0]);x['m_nElementCount']=len(p);x['m_inputLayoutFields'][1]['m_Format']=34 if abs(m[4]).max()>1 else 37;e=R.encode_vertices(v,fv);x['m_nBlockIndex']=add(b'MVTX',e);assert (R.decode_vertices(out,x)==v).all();vbs.append(x)
            y=copy.deepcopy(ctrl['m_indexBuffers'][0]);y['m_nElementCount']=f.size;y['m_nBlockIndex']=add(b'MIDX',enc_index(f));g=R.decode_indices(out,y).reshape(-1,3);canon=lambda t:np.sort([tuple(np.roll(r,-r.argmin())) for r in t[:200]],0);assert (canon(g)==canon(f)).all();ibs.append(y);allP.append(p);allB.append((m[2],m[3]))
            print(f'  {name:9} {mat:17} v {len(p):6} t {len(f):6} uvd {den:.0f}')
        p=np.concatenate(allP);bb=np.concatenate([b for b,_ in allB]);ww=np.concatenate([w for _,w in allB]);o['m_vMinBounds']=[float(x) for x in p.min(0)];o['m_vMaxBounds']=[float(x) for x in p.max(0)];bl=[]
        for i in used:
            e=copy.deepcopy(known[names[i]]);I=np.array([float(x) for x in e['m_invBindPose']]).reshape(3,4);q=p[((bb==i)&(ww>1e-3)).any(1)]@I[:,:3].T+I[:,3];lo,hi=q.min(0),q.max(0);e['m_bbox']={'m_vecCenter':[float(x) for x in (lo+hi)/2],'m_vecSize':[float(x) for x in hi-lo]};e['m_flSphereRadius']=float(np.linalg.norm(q,axis=1).max());bl.append(e)
        md['m_skeleton']['m_bones']=bl;md['m_skeleton']['m_nBoneWeightCount']=4;ctrl['m_vertexBuffers']=vbs;ctrl['m_indexBuffers']=ibs;ctrl['m_toolsBuffers']=[];ctrl['m_nDataBlock']=add(b'MDAT',kv3_write_block(md));meshes.append({'mesh':ctrl,'bones':[names[i] for i in used],'hosts':hosts})
    for name,hosts,parts in models or guns:emit(name,hosts,parts)
    if not models:emit('face',['abrams_face_model']+[f'abrams_face_model_lod{i}' for i in(1,2,3)],[('sully_fur_detail',detail)]+horns)
    for i,(fr,wd) in enumerate(((1,1),(.5,1.45),(.25,2.1),(.15,2.8)) if not models else ()):
        emit(f'body{i}',['abrams_model'+(f'_lod{i}' if i else '')],[('sully_fur_skin',skin)]+[('sully_fur_fur',c) for c in chunks(furlod(fr,wd))])
    add(b'CTRL',kv3_write_block({'refined':True,'materials':[DIR+f'sully_{x}.vmat' for x in('fur_skin','fur_detail','fur_fur','gun','glow_rim','glow_arcs','glow_smoke')],'meshes':meshes}))
    OUT.mkdir(parents=True,exist_ok=True);write_resource(OUT/'donor.vmdl_c',base[1],out);print('donor',(OUT/'donor.vmdl_c').stat().st_size)
def inches(m):
    """From the source steps' metres (front is -y) to Abrams' own space."""
    turn=lambda a:np.stack([-a[:,1],a[:,0],a[:,2]],1).astype(float);return [turn(m[0])/.0254,turn(m[1]),*m[2:]]
def main():
    import gun
    def gun_color(name,rgba):
        c=np.where(rgba<=.04045,rgba/12.92,((rgba+.055)/1.055)**2.4);c[...,3]=rgba[...,3]
        fix=lambda a:np.dstack([np.where(a[...,:3]<=.0031308,a[...,:3]*12.92,1.055*np.maximum(a[...,:3],1e-9)**(1/2.4)-.055),a[...,3]])
        vtex(name,tpl(A,'donor_body_png_8bbbaa17.vtex_c'),pyramid(c,lambda a:(fix(a)*255).round().clip(0,255).astype('u1')))
    def gun_normal(name,rough):
        flat=lambda a:(np.dstack([np.full(a.shape[:2],.50196),np.full(a.shape[:2],.50196),a[...,0],np.ones(a.shape[:2])])*255).round().astype('u1')
        vtex(name,tpl(A,'donor_body_normal_png_138a7f39.vtex_c'),pyramid(rough[...,None],flat))
    gun.add(assets,Path(S)/'tmp.bin',gun_color,gun_normal)
    M=np.load(S+'mesh.npz');names=[str(x) for x in M['names']];mesh=lambda k:inches([M[k+x] for x in'PNBWUF'])
    for f in('skin','detail','fur'):color('sully_fur_'+f,f't_{f}.png')
    normal('sully_fur_skin_n',str(OUT/'source/body_base_nrm.png'),.86)
    assets[DIR+'sully_fur_flat_n.vtex_c']=tpl(A,'eyes_vmat_g_tnormalroughness_d62ad136.vtex_c');assets[DIR+'sully_fur_ao.vtex_c']=tpl(A,'body_vmat_g_tambientocclusion_77e119ed.vtex_c')
    vmat('sully_fur_skin','sully_fur_skin','sully_fur_skin_n',.86);vmat('sully_fur_detail','sully_fur_detail','sully_fur_flat_n',.8);vmat('sully_fur_fur','sully_fur_fur','sully_fur_flat_n',.8)
    shells=np.load(S+'shells.npz')
    def layers(what):
        out=[];on=names.index('weapon' if what=='gun' else 'head')
        for l in('rim','arcs','smoke'):
            p,n,u,f=[shells[f'{what}_{l}_{k}'] for k in'PNUF'];w=np.zeros((len(p),4));w[:,0]=1;m=[p.astype(float),n.astype(float),np.full((len(p),4),on),w,u.astype(float),f]
            out.append(('sully_glow_'+l,m if what=='gun' else inches(m)))
        return out
    guns=[]
    for f,hosts in(('gun',['gun_model']),('gun_far',[f'gun_model_lod{k}' for k in(1,2,3)])):
        z=np.load(S+f+'.npz');q=z['P'].astype(float);w=np.zeros((len(q),4));w[:,0]=1;bb=np.zeros((len(q),4),int);bb[:,0]=np.array([names.index(str(x)) for x in z['bones']])[z['B']]
        guns.append((f,hosts,[('sully_gun',[q,z['N'].astype(float),bb,w,z['U'].astype(float),z['F']])]+layers('gun')))
    glow=layers('horn');skin,detail,fur,horns=refine(mesh('skin'),mesh('detail'),mesh('fur'),[m for _,m in glow])
    write_donor(guns,skin,detail,fur,[(n,m) for(n,_),m in zip(glow,horns)])
    import polish;polish.polish(assets,skin)
    B.write_vpk(OUT/'assets.vpk',assets);print('assets',(OUT/'assets.vpk').stat().st_size)
if __name__=='__main__':main()

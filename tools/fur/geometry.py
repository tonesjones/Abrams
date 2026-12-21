"""Step 3: turn the fur strips into opaque tufts, groom them, and bake the textures.
"""
import sys;from pathlib import Path;ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tools/SpliceHost')]
import numpy as np;from PIL import Image
S=str(ROOT/'model_work/fur/work')+'/';T=str(ROOT/'model_work/fur/source')+'/'
from scipy.sparse import coo_matrix;from scipy.sparse.csgraph import connected_components
Z=np.load(S+'fit.npz');names=[str(n) for n in Z['parts']];g=lambda i:{k:Z[f'm{i}{k}'] for k in'PNBWFUV'}
def lin(a):return np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4)
def srgb(a):a=np.clip(a,0,1);return np.where(a<=.0031308,a*12.92,1.055*a**(1/2.4)-.055)
GAIN,SAT=.50,1.18   # Deadlock's hero lighting lifts albedo a lot; compensate
def grade(c):
    c=lin(c)*GAIN;l=(c@[.2126,.7152,.0722])[...,None];return srgb(np.clip(l+(c-l)*SAT,0,1))
rgb=lambda f:np.asarray(Image.open(T+f).convert('RGB')).astype(float)/255
def groom(fr):
    """Comb each tuft down along the body and take its shading from the skin beneath."""
    from scipy.spatial import cKDTree
    sk=g(next(i for i,x in enumerate(names) if 'body base' in x));tr=cKDTree(sk['P'])
    P=fr['P'].reshape(-1,9,3).copy();root=P[:,:2].mean(1);tip=P[:,6:].mean(1);dist,ix=tr.query(root,k=6)
    n=sk['N'][ix].mean(1);n/=np.linalg.norm(n,axis=1,keepdims=True)
    d=tip-root;L=np.linalg.norm(d,axis=1,keepdims=True);d=d/L
    lift=(d*n).sum(1)                                  # how far it stands off the skin
    down=np.array([0,0,-1.])-n*(-n[:,2:3]);m=np.linalg.norm(down,axis=1,keepdims=True)
    along=d-n*lift[:,None];along/=np.linalg.norm(along,axis=1,keepdims=True)+1e-9
    out=np.where(root[:,:1]>0,1.,-1.)*np.array([1.,0,0]);dn=np.where(m>.25,down/np.maximum(m,1e-6),0)
    # upper back, shoulders and arms were groomed for a T-pose: follow gravity there instead
    sh=np.clip((root[:,2]-1.5)/.5,0,1)*np.clip((np.abs(root[:,0])-.24)/.2,0,1)*(np.array([ 'fur 6' not in x and 'fur 5' not in x for x in PART]))
    t=along+dn*(1.5*sh)[:,None];t/=np.linalg.norm(t,axis=1,keepdims=True)
    lim=np.where(np.array(['fur 6' in x for x in PART]),.45,.36);k=np.minimum(lift,lim).clip(.05);e=t*np.sqrt(1-k**2)[:,None]+n*k[:,None]
    # rigid rotation d -> e about the root
    ax=np.cross(d,e);c=(d*e).sum(1);v=P-root[:,None];kx=ax[:,None];P2=root[:,None]+v*c[:,None,None]+np.cross(np.broadcast_to(kx,v.shape),v)+kx*(v*kx).sum(2,keepdims=True)/(1+c).clip(.15)[:,None,None]
    # shoulder tufts: shorter, and drooping instead of standing out sideways
    q=(P2-root[:,None]);r=np.linalg.norm(q,axis=2)/L;top=sh*np.clip((n[:,2]-.15)/.5,0,1)
    q*=(1-.38*top)[:,None,None];q[:,:,2]-=(.42*top*L[:,0])[:,None]*r**2;P2=root[:,None]+q
    # keep every tuft on the outside of the skin
    X=P2.reshape(-1,3);v=np.tile([.0,.0,.42,.46,.4,.44,.84,1,.88],len(P2));dd,j=tr.query(X,k=4);nn=sk['N'][j].mean(1);nn/=np.linalg.norm(nn,axis=1,keepdims=True)
    h=((X-sk['P'][j].mean(1))*nn).sum(1);want=.004+.016*v;push=np.where((h>-.12)&(dd[:,0]<.14),np.maximum(want-h,0),0)*(v>0);X=X+nn*push[:,None]
    fr['P']=X;dd,j=tr.query(fr['P'],k=4);N2=sk['N'][j].mean(1);N2=.85*N2+.15*np.repeat(e,9,0);fr['N']=N2/np.linalg.norm(N2,axis=1,keepdims=True)
    F=fr['F'].reshape(-1,7,3);A=fr['P'];fn=np.cross(A[F[:,:,1]]-A[F[:,:,0]],A[F[:,:,2]]-A[F[:,:,0]]);bad=np.einsum('ctk,ck->c',fn,n)<0;F[bad]=F[bad][:,:,::-1];fn=fn.sum(1);fn[bad]*=-1;fn/=np.linalg.norm(fn,axis=1,keepdims=True)+1e-9
    f9=np.repeat(fn,9,0);N3=fr['N'];low=(N3*f9).sum(1,keepdims=True);N3=N3+f9*np.maximum(.25-low,0)*1.1;fr['N']=N3/np.linalg.norm(N3,axis=1,keepdims=True);fr['F']=F.reshape(-1,3)
    # weights under the root so tufts move with the skin they grow from
    return fr
PART=[]
def main(gain=True):
    gr=grade if gain else (lambda c:c)
    base=rgb('body_base_base.png');ao=np.asarray(Image.open(T+'body_base_ao.png').convert('L')).astype(float)[...,None]/255
    # the bare lips are far brighter than the fur around them: tone them down
    from PIL import ImageDraw,ImageFilter
    K=np.load(S+'k.npz');lip=[j for j,n in enumerate(K['bn']) if str(n).startswith('head lip')];lw=(K['m0W']*np.isin(K['m0B'],lip)).sum(1);mask=Image.new('L',(1024,1024));dr=ImageDraw.Draw(mask)
    for f in K['m0F'][lw[K['m0F']].min(1)>.55]:dr.polygon([(float(u*1024),float((1-v)*1024)) for u,v in K['m0U'][f]],fill=255)
    lm=np.asarray(mask.filter(ImageFilter.GaussianBlur(5))).astype(float)[...,None]/255;base=base*(1-lm*(1-np.array([.50,.62,.64])))
    Image.fromarray((gr(base*(.55+.45*ao))*255).round().astype('u1')).resize((2048,2048),Image.LANCZOS).save(S+'t_skin.png')
    A=np.zeros((2048,2048,3))+.1
    # detail atlas: teeth top-left, eyeball top-right, iris bottom-left
    put=lambda f,x,y,k=1.:A.__setitem__((slice(y,y+1024),slice(x,x+1024)),np.asarray(Image.fromarray((gr(rgb(f))*255*k).clip(0,255).astype('u1')).resize((1024,1024),Image.LANCZOS))/255.)
    put('face_mouth_base.png',0,0);put('face_eyeball_base.png',1024,0);put('face_eyecolor_base.png',0,1024,1.9);Image.fromarray((A*255).astype('u1')).save(S+'t_detail.png')
    # fur palette: one tile per colour, strand shading on top
    fc=rgb('body_base_fur.png');fur=[i for i,n in enumerate(names) if 'fur' in n];cards=[];P0=[]
    for i in fur:
        m=g(i);c=len(m['P']);e=np.r_[m['F'][:,[0,1]],m['F'][:,[1,2]]];k,l=connected_components(coo_matrix((np.ones(len(e)),(e[:,0],e[:,1])),(c,c)))
        o=np.argsort(l,kind='stable');b=np.r_[0,np.cumsum(np.bincount(l))]
        U=m['U'];Vv=m['V'];px=(np.stack([Vv[:,0],1-Vv[:,1]],1)*1023).round().astype(int).clip(0,1023);col=fc[px[:,1],px[:,0]]
        for j in range(k):
            q=o[b[j]:b[j+1]]
            if len(q)<7:continue
            cards.append((i,q,col[q].mean(0),q[np.argsort(U[q,1])]))
    C=np.array([c[2] for c in cards]);l=C@[.2126,.7152,.0722];C=C*np.maximum(1,.36/np.maximum(l,.02))[:,None]*(l<.36)[:,None]+C*(l>=.36)[:,None];C[l<.12]=np.array([.17,.42,.42])  # roots that sampled painted shadow
    rng=np.random.default_rng(3);K=64;ce=C[rng.choice(len(C),K,False)]
    for _ in range(25):
        a=((C[:,None]-ce)**2).sum(2).argmin(1);ce=np.array([C[a==k].mean(0) if (a==k).any() else ce[k] for k in range(K)])
    print('cards',len(cards),'palette err',np.abs(C-ce[a]).mean().round(4))
    N=2048;t=N//8;v=np.linspace(1,0,t)[:,None];u=np.linspace(0,1,t)[None]
    r=np.random.default_rng(1);st=np.zeros((1,t))
    for f,w in((7,.35),(13,.3),(23,.2),(41,.15)):st+=w*np.sin(2*np.pi*(f*u+r.random()))
    shade=(.52+.50*v**.8)*(1+.13*st);At=np.zeros((N,N,3))
    for k in range(K):At[(k//8)*t:(k//8+1)*t,(k%8)*t:(k%8+1)*t]=gr(np.clip(ce[k]*shade[...,None],0,1))
    Image.fromarray((At*255).round().clip(0,255).astype('u1')).save(S+'t_fur.png')
    # card template (u, v): rooted sheet that splits into tapered tufts
    tu=np.array([[.05,0],[.95,0],[0,.42],[.34,.46],[.67,.40],[1,.44],[.10,.84],[.52,1.0],[.90,.88]]);tf=np.array([[0,3,2],[0,1,4],[0,4,3],[1,5,4],[2,3,6],[3,4,7],[4,5,8]])
    PART.clear();out={k:[] for k in'PNBWUF'};n=0
    M={i:g(i) for i in fur}
    for ci,(i,q,_,_) in enumerate(cards):
        m=M[i];U=m['U'][q].copy();U[:,0]-=np.floor(U[:,0].min()+1e-4);vv=U[:,1]
        def side(s):
            k=np.nonzero(np.abs(U[:,0]-s)<.02)[0];tip=vv.argmax();k=np.r_[k[np.argsort(vv[k])],tip] if tip not in k else k[np.argsort(vv[k])];return k
        L,R=side(0),side(1)
        if len(L)<2 or len(R)<2:continue
        mir=r.random()<.5;TU=tu.copy()
        TU[:,1]=np.where(TU[:,1]>0,(TU[:,1]+r.uniform(-.04,.04,9)).clip(.3,1.),0)
        if mir:TU[:,0]=1-TU[:,0]
        def samp(a,k,x):
            y=vv[k];return np.stack([np.interp(x,y,a[q[k],c]) for c in range(a.shape[1])],1)
        # tip rows narrow with the original strip
        pl,pr=samp(m['P'],L,TU[:,1]),samp(m['P'],R,TU[:,1]);p=pl+(pr-pl)*TU[:,:1]
        nl,nr=samp(m['N'],L,TU[:,1]),samp(m['N'],R,TU[:,1]);nn=nl+(nr-nl)*TU[:,:1];nn/=np.linalg.norm(nn,axis=1,keepdims=True)+1e-9
        nr_=np.where(TU[:,0]<.5,L[np.abs(vv[L][None]-TU[:,1:]).argmin(1)],R[np.abs(vv[R][None]-TU[:,1:]).argmin(1)]);s=q[nr_]
        f=tf[:,::-1].copy() if mir else tf.copy()
        fn=np.cross(p[f[:,1]]-p[f[:,0]],p[f[:,2]]-p[f[:,0]]).sum(0)
        if fn@nn.sum(0)<0:f=f[:,::-1]
        k=a[ci];uu=((k%8)+.03+.94*TU[:,0])/8;w=((k//8)+1-.03-.94*TU[:,1])/8
        out['P'].append(p);out['N'].append(nn);out['B'].append(m['B'][s]);out['W'].append(m['W'][s]);out['U'].append(np.stack([uu,w],1));out['F'].append(f+n);n+=9;PART.append(names[i])
    fr={k:np.concatenate(v) for k,v in out.items()};fr=groom(fr);0
    def join(L,tr):
        r={k:[] for k in'PNBWUF'};n=0
        for i,(sx,sy,ox,oy) in zip(L,tr):
            m=g(i);u=np.stack([m['U'][:,0],1-m['U'][:,1]],1)*[sx,sy]+[ox,oy]
            for k,x in zip('PNBWUF',(m['P'],m['N'],m['B'],m['W'],u,m['F']+n)):r[k].append(x)
            n+=len(u)
        return {k:np.concatenate(v) for k,v in r.items()}
    f=lambda s:next(i for i,x in enumerate(names) if s in x)
    skin=join([f('body base'),f('horns')],[(1,1,0,0)]*2);det=join([f('teeth'),f('eyeballs'),f('eyecolor')],[(.5,.5,0,0),(.5,.5,.5,0),(.5,.5,0,.5)])
    R={}
    for n_,m in(('skin',skin),('detail',det),('fur',fr)):
        print(n_,'verts',len(m['P']),'tris',len(m['F']))
        for k in'PNBWUF':R[n_+k]=m[k]
    np.savez(S+'mesh.npz',names=Z['names'],**R)
if __name__=='__main__':main()

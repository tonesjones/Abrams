"""Step 2: pose and scale the mesh onto stock Abrams' bind pose (metres, front = -Y).
"""
import sys;from pathlib import Path;ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tools/SpliceHost')]
import sys;
import numpy as np,re,build_skin as B
from resource_io import *
S=str(ROOT/'model_work/fur/work')+'/'
D=np.load(S+'k.npz');BN=[str(x) for x in D['bn']];BH=D['bh'];IX={n:i for i,n in enumerate(BN)};par=D['bp']
d=B.block_value(read_resource(B.STOCK)[2],b'DATA');sk=d['m_modelSkeleton'];TN=[str(n) for n in sk['m_boneName']]
def qm(q):
    x,y,z,w=q;return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
G=[]
for p,q,k in zip(sk['m_bonePosParent'],sk['m_boneRotParent'],sk['m_nParent']):
    M=np.eye(4);M[:3,:3]=qm([float(v) for v in q]);M[:3,3]=[float(v) for v in p];G.append(M if k<0 else G[k]@M)
TJ={n:np.array([g[1,3],-g[0,3],g[2,3]])*.0254 for n,g in zip(TN,G)}
sj=lambda n:BH[IX[n]]
unit=lambda v:v/np.linalg.norm(v)
P=dict(girth=1.19,zs=[-.02,.10,.196,.443,.753,.90,1.152,1.438,1.70,1.937,2.6],zd=[.0,.12,.24,.66,1.16,1.33,1.62,1.92,2.14,2.36,3.05],
       ys=[0,.196,.7,1.152,1.438,1.9,2.6],yo=[.12,.13,.10,.12,.15,.18,.18],lid=58.)
def trunk(X):
    g=P['girth'];return np.stack([X[:,0]*g,X[:,1]*g+np.interp(X[:,2],P['ys'],P['yo']),np.interp(X[:,2],P['zs'],P['zd'])],1)
def frame(a,b,across):
    x=unit(b-a);y=unit(across-x*(across@x));return np.stack([x,y,np.cross(x,y)],1)
def seg(sa,sb,da,db,sac,dac,girth,maxax=9):
    """affine: src segment -> dst segment; axial scale matches lengths, girth fixed"""
    Fs=frame(sa,sb,sac);Fd=frame(da,db,dac);ax=min(np.linalg.norm(db-da)/np.linalg.norm(sb-sa),maxax);A=Fd@np.diag([ax,girth,girth])@Fs.T;return A,da-A@sa
HEAD=1.21
# stand upright: straighten the source's hunched upper spine and neck (degrees back)
UPPER,NECK=24.,17.
def rotx(deg,c):
    a=np.radians(-deg);R=np.array([[1,0,0],[0,np.cos(a),-np.sin(a)],[0,np.sin(a),np.cos(a)]]);return R,c-R@c
_u=rotx(UPPER,sj('spine upper'));_n=rotx(NECK,sj('head neck lower'));_n=(_u[0]@_n[0],_u[0]@_n[1]+_u[1])
POSTURE={'spine upper':_u,'head neck lower':_n,'arm left shoulder 1':_u,'arm right shoulder 1':_u}
def upright(V,W,Bi):
    o=V.copy()
    for n,(R,t) in POSTURE.items():o+=(W*(Bi==IX[n])).sum(1)[:,None]*(V@R.T+t-V)
    return o
hs=sj('head neck upper');hd=trunk((_n[0]@hs+_n[1])[None])[0]+np.array([0,.0,.03])
X={};T={}   # src bone -> affine or 'trunk'; src bone -> target bone(s)
Y=np.array([0,1.,0])
for side,q,m in(('left','L',1),('right','R',-1)):
    a=lambda n:sj(f'arm {side} '+n);t=lambda n:TJ[n+'_'+q]
    out=np.array([m*.125,0,.03]);sh=t('arm_upper')+out;el=t('arm_lower')+out*.45;wr=t('hand')
    U=seg(a('shoulder 2'),a('elbow'),sh,el,Y,Y,1.10);L=seg(a('elbow'),a('wrist'),el,wr,Y,Y,1.05)
    dac=TJ['finger_pinky_0_'+q]-TJ['finger_index_0_'+q];sac=a('finger 4a')-a('finger 2a');H=seg(a('wrist'),a('finger 3a'),wr,t('finger_middle_0')*.6+t('finger_ring_0')*.4,sac,dac,.94)
    for n in('shoulder 2','shoulder 2 adj. 1','shoulder 2 adj. 2','shoulder 2 adj. 3'):X[f'arm {side} '+n]=U
    for n in('elbow','elbow adj. 1','elbow adj. 2','elbow adj. 3'):X[f'arm {side} '+n]=L
    X[f'arm {side} wrist']=H
    T.update({f'arm {side} shoulder 1':'clavicle_'+q,f'arm {side} shoulder 2':'arm_upper_'+q,f'arm {side} shoulder 2 adj. 1':'arm_upper_'+q,f'arm {side} shoulder 2 adj. 2':f'arm_upper_{q}_TWIST',f'arm {side} shoulder 2 adj. 3':f'arm_upper_{q}_TWIST1',
      f'arm {side} elbow':'arm_lower_'+q,f'arm {side} elbow adj. 1':'arm_lower_'+q,f'arm {side} elbow adj. 2':f'arm_lower_{q}_TWIST',f'arm {side} elbow adj. 3':f'arm_lower_{q}_TWIST1',f'arm {side} wrist':'hand_'+q})
    for i,f in((1,'thumb'),(2,'index'),(3,'middle'),(4,'pinky')):
        # keep the source finger's own base position on the hand, then follow the target joints' directions
        J=[t(f'finger_{f}_{k}') for k in range(3)];J.append(TJ.get(f'finger_{f}_end_{q}',J[2]+(J[2]-J[1])))
        base=H[0]@a(f'finger {i}a')+H[1];off=(base-J[0])*(.75 if i!=1 else .5);prev=J[0]+off
        for k,c in enumerate('abc'):
            nx=a(f'finger {i}{"bc"[k]}') if k<2 else a(f'finger {i}c_end');da=J[k]+off*(1-.2*k);db=J[k+1]+off*(1-.2*(k+1))
            X[f'arm {side} finger {i}{c}']=seg(a(f'finger {i}{c}'),nx,da,db,sac,dac,.86,1.25);T[f'arm {side} finger {i}{c}']=f'finger_{f}_{k}_{q}'
    for n,b in(('thigh','leg_upper'),('thigh adj. 1','leg_upper'),('knee','leg_lower'),('knee adj. 1','leg_lower'),('ankle','ankle')):T[f'leg {side} '+n]=f'{b}_{q}'
    for n in BN:
        if n.startswith(f'leg {side} toes'):T[n]='ball_'+q
for n,b in(('root pelvis','pelvis'),('root hips','pelvis'),('root ground','pelvis'),('spine lower','spine_0'),('spine middle','spine_1'),('spine upper','spine_3'),('head neck lower','neck_0')):T[n]=b
A=np.eye(3)*HEAD
for n in BN:
    if n.startswith(('head','unused head')) and n!='head neck lower':X[n]=(A,hd-A@hs);T[n]='head'
# tail: one smooth curve that sweeps back and curls up, carried by Abrams' simulated tail chain
from scipy.interpolate import CubicSpline
ts=[sj(f'spine tail {i}') for i in(1,2,3,4)]+[sj('spine tail 4_end')];TA=ts[0];TL=np.linalg.norm(ts[-1]-TA);TD=(ts[-1]-TA)/TL;TN_=np.cross(np.array([1.,0,0]),TD)
r=trunk(TA[None])[0]
CURL=np.array([[r[1],r[2]],[r[1]+.17,r[2]-.27],[.83,.75],[1.02,.56],[1.26,.48],[1.49,.56],[1.59,.76],[1.50,.93],[1.36,.93]])   # (back, up) in metres
_a=np.r_[0,np.cumsum(np.linalg.norm(np.diff(CURL,axis=0),axis=1))];_a/=_a[-1];_c=CubicSpline(_a,CURL);_g=np.linspace(-.12,1.1,600)
_q=np.where(_g[:,None]<0,CURL[0]+_g[:,None]*_c(0,1),np.where(_g[:,None]>1,CURL[-1]+(_g[:,None]-1)*.22*_c(1,1),_c(np.clip(_g,0,1))))
TAIL_BONES=[f'tail_{k}' for k in range(4,14)]+['tail_end']
_all=np.concatenate([D[f'm{i}P'][(D[f'm{i}W']*np.isin(D[f'm{i}B'],[IX['spine tail 4']])).sum(1)>.5] for i in range(2)]);TU=((_all-TA)@TD).max()/TL
def tail_u(V):return np.clip((V-TA)@TD/TL/TU,-.12,1.1)
def tail_map(V):
    u=tail_u(V);c=np.stack([np.interp(u,_g,_q[:,k]) for k in(0,1)],1);e=1e-3;t=np.stack([np.interp(u+e,_g,_q[:,k])-np.interp(u-e,_g,_q[:,k]) for k in(0,1)],1);t/=np.linalg.norm(t,axis=1,keepdims=True)+1e-12
    n=np.stack([-t[:,1],t[:,0]],1);h=(V-TA)@TN_;over=((V-TA)@TD/TL/TU-u)*TL
    side=np.sign(TN_[1]*-TD[2]+TN_[2]*TD[1]);k=1.12*side*h[:,None]
    yz=c+n*k+t*over[:,None]*.3;return np.stack([V[:,0]*1.12,yz[:,0],yz[:,1]],1)
for i in range(4):X[f'spine tail {i+1}']='tail';T[f'spine tail {i+1}']='tail_4'
def lids(V,W,Bi):
    """Open the eyes with the rig's own eyelid bones."""
    V=V.copy()
    for side in('left','right'):
        c=sj(f'head eyeball {side}')
        for part,ang in(('upper',P['lid']),('lower',-32.)):
            ids=[IX[n] for n in BN if n.startswith(f'head eyelid {part} {side}')];w=(W*np.isin(Bi,ids)).sum(1)
            a=np.radians(-ang);R=np.array([[1,0,0],[0,np.cos(a),-np.sin(a)],[0,np.sin(a),np.cos(a)]]);V+=w[:,None]*((V-c)@R.T+c-V)
    return V
# open smile, posed with the rig's own mouth bones: jaw angle, then (out, back, up) moves in source metres
JAW=6.5
SMILE={'head lip corner upper':(.058,.034,.060),'head lip upper':(.026,.010,.026),'head lip lower':(.030,.012,.020),'head mouth 2':(.040,.018,.052),
       'head mouth 3':(.018,.0,.034),'head mouth 1':(.012,.0,.018),'head cheek 2':(.020,-.012,.036),'head cheek 1':(.010,-.008,.024),'head cheek 3':(.016,.0,.018),
       'head eyebrow 1':(.0,.004,.040),'head eyebrow 2':(.004,.004,.034),'head eyebrow 3':(.006,.0,.016),'head eyebrow fold':(.0,.004,.026)}
def smile_deltas():
    """Per-bone (rotation, translation) with children following their parents."""
    out={}
    def delta(b):
        if b in out:return out[b]
        n=BN[b];up=(np.eye(3),np.zeros(3)) if par[b]<0 else delta(par[b]);R,t=np.eye(3),np.zeros(3);h=BH[b]
        if n=='head jaw':a=np.radians(JAW);R=np.array([[1,0,0],[0,np.cos(a),-np.sin(a)],[0,np.sin(a),np.cos(a)]]);t=h-R@h
        for side,m in(('left',1),('right',-1)):
            k=n.replace(' '+side,'')
            if ' '+side in n and k in SMILE:t=np.array(SMILE[k])*[m,1,1]
        if n=='head lip lower middle':t=np.array([0,.0,.004])
        if n=='head lip upper middle':t=np.array([0,.0,.012])
        if n=='head eyebrow middle':t=np.array([0,.004,.036])
        out[b]=(up[0]@R,up[0]@t+up[1]);return out[b]
    for b in range(len(BN)):delta(b)
    return out
SM=smile_deltas()
def smile(V,W,Bi):
    o=V.copy()
    for b in np.unique(Bi[W>0]):
        R,t=SM[b]
        if np.allclose(R,np.eye(3)) and np.allclose(t,0):continue
        w=(W*(Bi==b)).sum(1)[:,None];o+=w*(V@R.T+t-V)
    return o
def fit(i):
    V,W,Bi=D[f'm{i}P'],D[f'm{i}W'].copy(),D[f'm{i}B'];W/=W.sum(1,keepdims=True);N=D[f'm{i}N']
    def pos(V):
        V=smile(lids(V,W,Bi),W,Bi);tr=trunk(upright(V,W,Bi));tm=tail_map(V);o=np.zeros_like(V)
        for b in np.unique(Bi[W>0]):
            w=(W*(Bi==b)).sum(1)[:,None];x=X.get(BN[b]);o+=w*(tr if x is None else tm if isinstance(x,str) else V@x[0].T+x[1])
        return o
    Q=pos(V);e=2e-3
    # transform normals through the local deformation (inverse transpose of a numeric Jacobian)
    J=np.stack([(pos(V+np.eye(3)[k]*e)-Q)/e for k in range(3)],2);n=np.einsum('vij,vj->vi',np.linalg.inv(J).transpose(0,2,1),N);n/=np.linalg.norm(n,axis=1,keepdims=True)
    tb=np.array([TN.index(T[x]) if x in T else -1 for x in BN]);TB=tb[Bi];assert (TB[W>1e-6]>=0).all(),{BN[b] for b in Bi[(W>1e-6)&(TB<0)]}
    # tail: spread over the whole chain by distance along the curve
    tb_=TN.index('tail_4');tw=(W*(TB==tb_)).sum(1);u=np.clip(tail_u(V),0,1)*(len(TAIL_BONES)-1);lo=np.minimum(u.astype(int),len(TAIL_BONES)-2)
    for v in np.nonzero(tw>1e-6)[0]:
        a={int(b):w for b,w in zip(TB[v],W[v]) if w>0 and b!=tb_};fr=u[v]-lo[v]
        for b,w in((TN.index(TAIL_BONES[lo[v]]),1-fr),(TN.index(TAIL_BONES[lo[v]+1]),fr)):a[b]=a.get(b,0)+tw[v]*w
        r=sorted(a.items(),key=lambda z:-z[1])[:4];TB[v]=[z[0] for z in r]+[0]*(4-len(r));W[v]=[z[1] for z in r]+[0]*(4-len(r));W[v]/=W[v].sum()
    # spine: Abrams' joints sit higher than this torso's own, so weight it by height
    ZB=[1.55,1.77,1.97,2.18,2.38];SB=[TN.index(x) for x in('pelvis','spine_0','spine_1','spine_2','spine_3')];sp=np.isin(TB,SB)
    hat=np.stack([np.interp(Q[:,2],ZB,np.eye(5)[k]) for k in range(5)],1)
    for v in np.nonzero((W*sp).sum(1)>1e-6)[0]:
        a={};t=0
        for b,w in zip(TB[v],W[v]):
            if w>0:
                if b in SB:t+=w
                else:a[b]=a.get(b,0)+w
        for b,h in zip(SB,hat[v]):
            if h>0:a[b]=a.get(b,0)+t*h
        r=sorted(a.items(),key=lambda z:-z[1])[:4];TB[v]=[z[0] for z in r]+[0]*(4-len(r));W[v]=[z[1] for z in r]+[0]*(4-len(r));W[v]/=W[v].sum()
    # soften the skin weights where shoulder, neck and back meet, so the surface does not tear open
    if i==0:
        from scipy.sparse import coo_matrix,diags
        _,wd=np.unique(D['m0P'].round(5),axis=0,return_inverse=True);wd=wd.reshape(-1);n_=wd.max()+1;f=wd[D['m0F']];e=np.r_[f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]];e=np.r_[e,e[:,::-1]]
        A=coo_matrix((np.ones(len(e)),(e[:,0],e[:,1])),(n_,n_)).tocsr();A.data[:]=1;A=diags(1/np.asarray(A.sum(1)).ravel())@A
        sw=np.zeros((n_,len(TN)));z=np.zeros(n_);x=np.zeros(n_);z[wd]=Q[:,2];x[wd]=abs(Q[:,0])
        for k in range(4):sw[wd,TB[:,k]]=0
        for k in range(4):
            u=np.zeros((n_,len(TN)));u[wd,TB[:,k]]=W[:,k];sw+=u
        hw=sw[:,TN.index('head')];k=(np.interp(z,[1.95,2.1,2.55,2.7],[0,1,1,0])*np.interp(x,[.62,.75],[1,0])*np.clip(1-3*hw,0,1))[:,None]
        for _ in range(12):sw=sw*(1-.6*k)+.6*k*(A@sw)
        t=np.argpartition(-sw,4,1)[:,:4];w=np.take_along_axis(sw,t,1);w/=w.sum(1,keepdims=True);TB,W=t[wd],w[wd]
    # knees: the visible knee sits lower than the joint, so split thigh/calf by height
    for q in'LR':
        up,lo=TN.index('leg_upper_'+q),TN.index('leg_lower_'+q);leg=np.isin(TB,(up,lo));s=np.clip((Q[:,2]-.70)/(.98-.70),0,1);s=s*s*(3-2*s)
        # rebuild rows that touch the leg
        for v in np.nonzero((W*leg).sum(1)>1e-6)[0]:
            a={};
            for b,w in zip(TB[v],W[v]):
                if w>0:a[b]=a.get(b,0)+w
            t=a.pop(up,0)+a.pop(lo,0);a[up]=t*s[v];a[lo]=t*(1-s[v]);r=sorted(a.items(),key=lambda z:-z[1])[:4];TB[v]=[z[0] for z in r]+[0]*(4-len(r));W[v]=[z[1] for z in r]+[0]*(4-len(r));W[v]/=W[v].sum()
    return Q,n,TB,W
if __name__=='__main__':
    import json
    out={'names':np.array(TN)}
    for i,n in enumerate(D['names']):
        Q,N,TB,W=fit(i);out|={f'm{i}P':Q,f'm{i}N':N,f'm{i}B':TB,f'm{i}W':W,f'm{i}F':D[f'm{i}F'],f'm{i}U':D[f'm{i}U'],f'm{i}V':D[f'm{i}V']};print(n,Q.min(0).round(2),Q.max(0).round(2))
    out['parts']=D['names'];np.savez(S+'fit.npz',**out)

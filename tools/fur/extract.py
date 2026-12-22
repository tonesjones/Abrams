"""Step 1: read the supplied FBX (needs `pip install bpy`).

Unpack the model download so that model_work/fur/source/ holds sulley.fbx and its textures.
The source is not in git: it is game art with an unclear licence.
"""
import sys;from pathlib import Path;ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tools/SpliceHost')]
import bpy,numpy as np,collections
S=str(ROOT/'model_work/fur/work')+'/';Path(S).mkdir(parents=True,exist_ok=True);bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.fbx(filepath=str(ROOT/'model_work/fur/source/sulley.fbx'))
out={};arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
bn=[b.name for b in arm.data.bones];out['bn']=np.array(bn);out['bh']=np.array([(arm.matrix_world@b.head_local)[:] for b in arm.data.bones]);out['bp']=np.array([bn.index(b.parent.name) if b.parent else -1 for b in arm.data.bones])
k=0;nm=[]
for o in bpy.data.objects:
    if o.type!='MESH' or ' BF_' in o.name:continue
    m=o.data;m.calc_loop_triangles();nl=len(m.loops);vi=np.zeros(nl,int);m.loops.foreach_get('vertex_index',vi)
    P=np.array([(o.matrix_world@v.co)[:] for v in m.vertices]);uv=[]
    for l in m.uv_layers[:2]:
        a=np.zeros(nl*2,'f4');l.data.foreach_get('uv',a);uv.append(a.reshape(-1,2))
    if len(uv)<2:uv.append(uv[0])
    T=np.array([t.loops[:] for t in m.loop_triangles]);N=np.array([n.vector[:] for n in m.corner_normals])
    # unique (vertex, uv) corners
    key=np.c_[vi,uv[0].round(5),uv[1].round(5),N.round(3)];_,f,inv=np.unique(key,axis=0,return_index=True,return_inverse=True);inv=inv.reshape(-1)
    gi=[bn.index(g.name) if g.name in bn else -1 for g in o.vertex_groups];W=np.zeros((len(P),4));B=np.zeros((len(P),4),int)
    for v in m.vertices:
        for j,g in enumerate(v.groups[:4]):W[v.index,j]=g.weight;B[v.index,j]=gi[g.group]
    n=f'm{k}';nm.append(o.name);out[n+'P']=P[vi[f]];out[n+'U']=uv[0][f];out[n+'V']=uv[1][f];out[n+'N']=N[f];out[n+'W']=W[vi[f]];out[n+'B']=B[vi[f]];out[n+'F']=inv[T];out[n+'I']=vi[f];k+=1
out['names']=np.array(nm);np.savez(S+'k.npz',**out)

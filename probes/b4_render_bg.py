# Render the background splat from the clip's own cameras; compare to cleaned frames (training views, so this is fit, not generalisation).
import sys,torch,numpy as np,json
from pathlib import Path
from PIL import Image
_l=torch.load
torch.load=lambda *a,**k:_l(*a,**{**k,'weights_only':False})
from nerfstudio.utils.eval_utils import eval_setup
cfg=Path(sys.argv[1]);out=Path(sys.argv[2])
_,p,_,_=eval_setup(cfg,test_mode='inference')
ds=p.datamanager.train_dataset; names=ds.image_filenames; print('train views',len(names),'gaussians',p.model.num_points)
ps=[]
for i in range(0,len(names),5):
    c=ds.cameras[i:i+1].to(p.device)
    with torch.no_grad(): o=p.model.get_outputs_for_camera(c)
    r=o['rgb'].clamp(0,1).cpu().numpy(); g=np.asarray(Image.open(names[i]).convert('RGB'))/255.
    assert r.shape==g.shape,(r.shape,g.shape)
    q=-10*np.log10(((r-g)**2).mean()); ps.append((names[i].stem,round(float(q),2)))
    Image.fromarray((r*255).astype('uint8')).save(out/f'{names[i].stem}.png')
v=[x[1] for x in ps]; print('PSNR n=%d median %.2f min %.2f max %.2f'%(len(v),np.median(v),min(v),max(v))); json.dump(ps,open(out/'psnr.json','w'))

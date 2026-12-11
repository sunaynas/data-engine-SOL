# Load the combined scene (objects + background splat) in OmniGibson and photograph it from the clip's own camera.
import os,json,numpy as np
os.environ.setdefault('OMNIGIBSON_HEADLESS','1')
import torch as th, omnigibson as og
from PIL import Image
from scipy.spatial.transform import Rotation as Ro
B=os.path.expanduser('~/vla-recon/repos/SimFoundry/'); D=os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),'../runs/b4/bgview'))
env=og.Environment(configs={'scene':{'type':'Scene','scene_file':B+'assets/scenes/b4_clip_A/b4_clip_A_scene_state_auto_bg.json','floor_plane_visible':False}})
print('objects',[o.name for o in env.scene.objects],flush=True)
M=np.array(json.load(open(B+'Data/b4_clip_A/auto_bg/splat/export/b4_clip_A_bg.ply.pose.json'))['M_src_to_og'])
T=json.load(open(B+'Data/b4_clip_A/auto_bg/splat/ns_data/transforms.json'))['frames']; cam=og.sim.viewer_camera
for n in ['0000','0044','0088','0177']:
    f=[x for x in T if n in x['file_path']][0]; P=M@np.array(f['transform_matrix'])
    cam.focal_length=cam.horizontal_aperture*f['fl_x']/f['w']
    cam.set_position_orientation(position=th.tensor(P[:3,3],dtype=th.float32),orientation=th.tensor(Ro.from_matrix(P[:3,:3]).as_quat(),dtype=th.float32))
    for _ in range(30): og.sim.render()
    rgb=cam.get_obs()[0]['rgb']; rgb=rgb.cpu().numpy() if hasattr(rgb,'cpu') else np.array(rgb)
    Image.fromarray(rgb[...,:3].astype('uint8')).save(f'{D}/og_{n}.png'); print('saved',n,rgb.shape,flush=True)
og.shutdown()

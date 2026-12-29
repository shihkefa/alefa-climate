"""AFW01 P19-H4 enclosure. Dimensions in mm. Run with Python 3.12.

The STL exports are oriented for printing, not assembly. The generator
uses the checked AFW01 outline directly. No external CAD files are needed.
Requires manifold3d==4.0.0, trimesh==5.2.5, numpy==2.3.5.
"""
from pathlib import Path
import math
import manifold3d as md
import numpy as np
import trimesh as tm

M = md.Manifold
out = Path(__file__).resolve().parent / "generated"
out.mkdir(exist_ok=True)
dia = 3.10

top=14.95
seam=6.0   # J1 housing underside and AFW01 top face
pcbholes=[(18.9,31.1),(23.85,8.6)]
sideholes=[(3.5,30.25),(42.93,2.95)]
def block(x,y,z,a,b,h):
 return M.cube((a,b,h)).translate((x,y,z))
def roundbox(x,y,z,a,b,h,r):
 return md.CrossSection.square((a-2*r,b-2*r)).offset(r,quality=48).extrude(h).translate((x+r,y+r,z))
def pin(x,y,z,r,h):
 return M.cylinder(h,r,quality=48).translate((x,y,z))
def outer(z,h):
 return roundbox(-3,-1.4,z,49,35.95,h,3.3)
def shell(z,h):
 inside=roundbox(-1.4,-.45,z-1,45.8,33.4,h+2,1.5)
 return outer(z,h)-inside
# The outside walls split on one horizontal plane at the foot of J1. USB is fully in the lid.
base=shell(-2.6,seam+2.6)+outer(-2.6,1.7)
lid=shell(seam,top-seam)+outer(top,2.25)
for x,y in sideholes:
 base+=pin(x,y,-1.15,2.45,7.15)
 lid+=(pin(x,y,seam,2.35,9.45)^block(-1,0,5,45.10,32.6,12))
 lid-=pin(x,y,5.55,.85,8.95)
for x,y in pcbholes:
 post=pin(x,y,-1.15,2.08,5.55)
 if x>22:post-=block(25.55,5,-2,3,8,8) # flat on U1 side leaves 0.35 mm nominal clearance
 base+=post
 lid+=pin(x,y,6.1,2.0,9.4)
 lid-=pin(x,y,5,0.85,9.5)
for x,y in pcbholes+sideholes:
 base-=pin(x,y,-4,1.2,11)
 base-=pin(x,y,-4,2.25,2.65)
# AFW01 integral PCB edge rests. A 0.1 mm reserve avoids rocking on the long rests.
base+=block(.25,8,-1.15,1.3,9,5.45)
base+=block(41.10,28,-1.15,1.35,4.3,5.45)
base+=block(6,.25,-1.15,10,1.6,5.45)
base+=block(21.6,32.55,-1.15,19.24,1.7,5.2)
# Open-top rear pocket for vertical PCB insertion. Preserve the lower lip.
base-=block(16.10,32.50,4.05,27.35,1.46,6.0)
for_j1=block(21.32,32.30,5.75,19.80,4,9.00)
base-=for_j1
lid-=for_j1
# Leave 0.30 mm clear above the two rear PCB shoulders.
lid-=block(16.10,32.50,4.05,27.35,1.46,2.25)
for i in range(5):lid-=pin(38.84-i*3.81,30.65,14.5,1.65,5)
def port(w,h,r,start,length):
 return roundbox(11.05-w/2,9.33-h/2,0,w,h,length,r).rotate((90,0,0)).translate((0,start+length,0))
cut=port(9.54,3.76,1.58,-2,2.1)
base-=cut
lid-=cut
socket=port(8.94,3.16,1.28,-1.695,7.35)
metal=socket-port(8.54,2.76,1.08,-1.8,6.8)
tongue=block(7.85,-.78,9.03,6.4,5,.6)

# Outside face stays flat on the print bed. The recessed beams flex along Y.
keys=[(6.46,8.61),(15.46,8.61)]
for x,y in keys:
 left=x<11
 stem=6.46 if left else 15.46
 def paddle(z,h,delta):
  return roundbox(x-3.55-delta,y-3.7-delta,z,7.1+2*delta,6.85+2*delta,h,1.6+delta)+roundbox(stem-2.25-delta,1.85-delta,z,4.5+2*delta,8.0+delta,h,1+delta)
 lid-=paddle(14.7,3,.75)
 lid+=paddle(16.20,1,0)
 lid+=roundbox(stem-2.25,0.38,16.20,4.5,3.04,1,1)
 for k in range(1 if left else 2):
  lid-=pin(x+(k-.5*(0 if left else 1))*2,y,16.85,.65,.6)
led_x,led_y=5.5,15.13
# PLP1-188-F. 0.188 inch behind the seat, 0.090 inch forward.
# Cylindrical bore, with chamfers on the inside and outside of the lid.
def bore(x,y,z,d):
 r=d/2
 return (pin(x,y,z-.1,r,2.45)+M.cylinder(.20,r+.20,r,quality=48).translate((x,y,z))+M.cylinder(.15,r,r+.15,quality=48).translate((x,y,z+2.10)))
lid-=bore(led_x,led_y,14.95,dia)
bivar=pin(led_x,led_y,10.1748,1.423,4.7752)+pin(led_x,led_y,13.68,1.905,1.27)+pin(led_x,led_y,14.95,1.50,2.286)
def flex(height):
 z=6+height+.35
 assert 8<z<15.5
 model=plain
 for x,y in keys:
  model+=pin(x,y,z,1.45,16.6-z)
  model+=M.cylinder(1.4,1.45,2.45,quality=40).translate((x,y,14.90))
 return model

for i in range(3):
 lid-=roundbox(3.8,21.8+i*2.9,14,11.5,1.55,6,.72)
# Move underside vents onto the right wall, separated from the DC module.
for i in range(5):
 base-=roundbox(9.9+i*3.05,0,0,1.6,4.65,4,.72).rotate((90,0,90)).translate((43,0,0))
# Unmarked top. Check that the former logo area is solid through the lid.
panel=block(23,5,14.951,19,16,2.248)
assert (panel-lid).volume()<1e-6
plain=lid
lid=flex(2.95)

sizes = [3.10, 3.15, 3.20, 3.25, 3.30]
coupon = roundbox(0, 0, 0, 42, 10, 2.25, 1.5) - pin(0, 5, -1, 1.7, 5)
for k, d in enumerate(sizes):
    coupon -= bore(6 + 8 * k, 5, 0, d)

# Geometry checks with the nominal component envelopes.
holes = pcbholes
polygon = np.array([(0.0, 0.0), (5.0, 0.0), (5.0, 2.0), (17.0, 2.0), (17.0, 0.0), (22.0, 0.0), (22.0, 5.9), (43.0, 5.9), (43.0, 33.65), (16.5, 33.65), (16.5, 26.0), (0.0, 26.0), (0.0, 0.0)])
pcb=md.CrossSection([polygon[:-1]]).extrude(1.6).translate((0,0,4.4))
for x,y in holes:pcb-=pin(x,y,4,1.2,4)
parts=[pcb,block(2,-.17,6,18,26.2,1.6)-socket,block(27.11,.8,6,13.08,23.5,2.8),block(21.7,26.95,6,19.04,7.4,8.5),block(4.05,-17.695,5.18,14,16,8.3),block(21.5,34.35,6,19.44,17,8),block(25.9,8.14,-.15,12,17.5,4.55)]
for i in range(5):
 for y in (30.65,):
  assert (lid^pin(38.84-i*3.81,y,14.5,1.55,10)).volume()<1e-6
parts.append(socket)
def clear(a,b,n):
 v=(a^b).volume()
 assert v<1e-6,(n,v,(a^b).bounding_box())
led=block(4.5,14.13,7.6,2,2,.95)
keys3=[pin(x,y,6,1.55,2.95) for x,y in keys]
devices=[parts[i] for i in (1,2,3,6,7)]+[led]+keys3
for k in range(5):
 devices.append(pin(38.84-3.81*k,30.65,.2,1.35,4.2))
# Invert the cover first. Shift the board towards J1 to bypass the USB lip,
# slide the USB through the opening, then seat the board and close the base.
dy=1.50
obstacles=[lid,bivar]
for offset in [-.15,0]:
 poses=[(0,dy,offset-25),(0,dy,offset),(0,0,offset),(0,0,0)]
 assert pcb.bounding_box()[5]+offset<=seam
 for stage,(a,b) in enumerate(zip(poses,poses[1:])):
  for i,part in enumerate(devices):
   path=M.batch_hull([part.translate(a),part.translate(b)])
   for j,solid in enumerate(obstacles):clear(path,solid,('slide',stage,i,j,offset))
 board_seat=md.CrossSection([polygon[:-1]]).extrude(1.6-offset).translate((0,0,4.4+offset))
 for j,solid in enumerate(obstacles):clear(board_seat,solid,('PCB seat',j))
board_path=md.CrossSection([polygon[:-1]]).extrude(26.6).translate((0,0,4.4))
clear(board_path,base,'PCB bottom closure')
for i,part in enumerate(devices):
 clear(M.batch_hull([part,part.translate((0,0,25))]),base,('bottom closure',i))
for cover,pipe in [(lid,bivar)]:
 clear(cover,pipe,'LED seat')
 for i,part in enumerate(parts+[led]+keys3):
  for j,wall in enumerate([base,cover,pipe]):
   clear(part,wall,('static',i,j))
 clear(base,cover,'closure')
 clear(base,pipe,'light')
 for dz in (.01,.1,.5,1,2,3,4,6,11,15):
  clear(base,cover.translate((0,0,dz)),('lid descent',dz))
for x,y in keys:
 for z in (9.30,8.95,8.70):
  plunger=pin(x,y,z,1.45,6)
  for part in [socket,led,parts[1],bivar,base]:clear(plunger,part,'button')
for y in [10.7,13.75,16.8,19.85,22.9]:
 clear(base,block(44,y-.2,1,3,.4,3.0),'side vent')
for x,y in pcbholes+sideholes:
 z0=seam if (x,y) in sideholes else 6.1
 screw=pin(x,y,-2.45,2.00,1.10)+pin(x,y,-1.35,1,z0+1.35)
 for part in parts+[base,lid]:clear(part,screw,('screw',x,y))
 assert 10.65-z0>=4 and 10.65<14.5
for i,a in enumerate(parts[1:],1):
 for j,b in enumerate(parts[i+1:],i+1):
  clear(a,b,('parts',i,j))
assert np.allclose(base.bounding_box(),[-3,-1.4,-2.6,46,34.55,seam])
assert seam==parts[3].bounding_box()[2] and seam+2.6==8.6
assert cut.bounding_box()[2]>seam+1.4
for cover in [lid]:
 assert np.allclose(cover.bounding_box(),[-3,-1.4,seam,46,34.55,17.20])
 contact=(base.slice(seam-.001)^cover.slice(seam+.001)).area()
 assert contact>190,contact
 print('Nominal contact area mm2:',contact)
def mesh(s):
 obj=s.to_mesh()
 return tm.Trimesh(obj.vert_properties[:,:3],obj.tri_verts,process=True)
def save(s,name):
 t=mesh(s)
 t.apply_scale([1,-1,1])
 if name.startswith('lid'):t.apply_transform(tm.transformations.rotation_matrix(math.pi,[1,0,0]))
 t.apply_translation(-t.bounds[0])
 f=out/(name+'.stl')
 t.export(f)
 test=tm.load_mesh(f)
 graph=[set() for _ in test.vertices]
 for a,b in test.edges:
  graph[a].add(b)
  graph[b].add(a)
 seen=set()
 todo=[0]
 while todo:
  pt=todo.pop()
  if pt not in seen:
   seen.add(pt)
   todo.extend(graph[pt]-seen)
 assert test.is_volume and test.is_watertight and len(seen)==len(graph),(name,test.is_volume,test.is_watertight,len(seen),len(graph),test.bounds)
 return [test.extents.round(2).tolist(),round(test.volume/1000,2)]

for x,y in pcbholes+sideholes:
 # Check clearance for centered 4.0 mm head and 0.20 mm off-axis placement.
 for theta in range(0,360,15):
  a=math.radians(theta)
  clear(base,pin(x+.2*math.cos(a),y+.2*math.sin(a),-3.5,2.0,2.149),('head',x,y,theta))
 # At least 0.80 mm left to outside.
 assert (pin(x,y,-2.59,3.05,1.23)-outer(-2.6,1.7)).volume()<1e-6
 # Solid seat under head around shaft clearance.
 seat=pin(x,y,-1.349,2.0,.44)-pin(x,y,-2,1.21,2)
 assert (seat-base).volume()<1e-6

for x,y in pcbholes+sideholes:
 clear(pin(x,y,6.11,.84,4.54),lid,'pilot')
for x,y in keys:
 clear(pin(x,y,8.7,1.45,5),parts[1],'plunger')

for z, r in [(14.96, .19), (16, 0), (17.19, .14)]:
    clear(lid, pin(led_x, led_y, z, dia / 2 + r - .01, .001), 'entry')
for i in range(5):
    clear(lid, pin(38.84-i*3.81,30.65,14.5,1.55,10), 'tool')

# Optional first-layer anti-warp tabs on the four corners.
ears = lid
for x in (-5., 48.):
    for y in (-3.4, 36.55):
        ears += pin(x, y, 17.0, 5.5, .2)
assert ((ears-lid)^block(-20,-20,0,100,100,16.999)).volume() < 1e-6
lid_name = f"lid_PLP1_188_F_{round(dia*100)}"
for name, solid in [
    ('base_H4', base),
    (lid_name, lid),
    (lid_name + '_ears', ears),
    ('lid_fit', coupon),
    ('lid_J1_test', lid ^ block(19.5,25,4,22.5,11,16)),
    ('lid_keys_test', lid ^ block(-.5,-2,5,21.6,14.6,16)),
    ('fit_H4', base ^ block(18.85,3.6,-3.1,10,10,8)),
]:
    print(name, save(solid, name))

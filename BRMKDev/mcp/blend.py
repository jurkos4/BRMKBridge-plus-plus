"""blender -b --factory-startup -P blend.py -- in out [object names,comma] : any 3D file Blender reads -> .fbx (for Unreal) / .blend / .glb / .obj"""
import bpy, sys
src, dst, names = (sys.argv[sys.argv.index('--') + 1:] + [''])[:3]
ext = src.rsplit('.', 1)[1].lower()
if ext == 'blend':
    bpy.ops.wm.open_mainfile(filepath=src, load_ui=False, use_scripts=False)          # scripts in a downloaded file never run
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    {'fbx': lambda: bpy.ops.import_scene.fbx(filepath=src), 'glb': lambda: bpy.ops.import_scene.gltf(filepath=src), 'gltf': lambda: bpy.ops.import_scene.gltf(filepath=src),
     'obj': lambda: bpy.ops.wm.obj_import(filepath=src), 'stl': lambda: bpy.ops.wm.stl_import(filepath=src), 'ply': lambda: bpy.ops.wm.ply_import(filepath=src),
     'usd': lambda: bpy.ops.wm.usd_import(filepath=src), 'usdz': lambda: bpy.ops.wm.usd_import(filepath=src), 'usdc': lambda: bpy.ops.wm.usd_import(filepath=src),
     'abc': lambda: bpy.ops.wm.alembic_import(filepath=src, as_background_job=False)}[ext]()
scene = bpy.data.scenes.get('brmk_out') or bpy.context.scene          # written by from_blender: only the chosen objects are in it
if bpy.context.window:
    bpy.context.window.scene = scene
want = [n for n in names.split(',') if n]
if bpy.context.object and bpy.context.object.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')
obs = [o for o in scene.objects if (o.name in want if want else not o.hide_get()) and o.type in ('MESH', 'ARMATURE', 'EMPTY', 'CURVE', 'FONT', 'SURFACE')]
assert obs, 'nothing to export; objects: ' + ', '.join(o.name for o in scene.objects)
bpy.ops.object.select_all(action='DESELECT')
for o in obs:
    o.select_set(True)
bpy.context.view_layer.objects.active = obs[0]
to = dst.rsplit('.', 1)[1].lower()
if to == 'fbx':
    bpy.ops.export_scene.fbx(filepath=dst, use_selection=True, mesh_smooth_type='FACE', use_mesh_modifiers=True, add_leaf_bones=False, use_tspace=True, path_mode='COPY', embed_textures=True,
                             bake_anim=any(o.type == 'ARMATURE' for o in obs), object_types={'MESH', 'ARMATURE', 'EMPTY', 'OTHER'})
elif to in ('glb', 'gltf'):
    bpy.ops.export_scene.gltf(filepath=dst, use_selection=True)
elif to == 'obj':
    bpy.ops.wm.obj_export(filepath=dst, export_selected_objects=True)
elif to == 'blend':
    bpy.ops.wm.save_as_mainfile(filepath=dst)
print('BLEND_OK', len(obs), sum(len(o.data.polygons) for o in obs if o.type == 'MESH'), [round(x, 3) for x in obs[0].dimensions])

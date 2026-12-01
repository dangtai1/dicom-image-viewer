"""Finite server-side CT benchmark. JSON contains no patient identifiers or paths."""
import argparse
import gc
import json
import platform
import os
import shutil
import resource
import subprocess
import time
import weakref
from pathlib import Path
import numpy as np
from medical_viewer.core.dicom_loader import scan_series, load_series, select_series
from medical_viewer.rendering.vtk_image import VtkImage
from medical_viewer.visualization.mpr_viewer import MprViewer
from medical_viewer.visualization.volume_renderer import VolumeRenderer
from medical_viewer.rendering.scene import Scene


def rss_mb():
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith('VmRSS:'):
            return int(line.split()[1])/1024


def gpu_counters():
    """Per-process DRM counters, deduplicated by device/client; shared RAM, not VRAM."""
    clients = {}
    for path in Path('/proc/self/fdinfo').glob('*'):
        try:
            fields = dict(line.split(':',1) for line in path.read_text().splitlines() if ':' in line)
        except (FileNotFoundError, PermissionError):
            continue
        if 'drm-client-id' in fields:
            clients[(fields.get('drm-pdev',''),fields['drm-client-id'])] = fields
    if not clients:
        return None
    return {'render_ns':sum(int(f.get('drm-engine-render','0').split()[0]) for f in clients.values()),
            'resident_shared_mb':sum(int(f.get('drm-resident-system0','0').split()[0]) for f in clients.values())/1024}


def measure(action):
    cpu=time.process_time(); start=time.perf_counter()
    value=action()
    elapsed=time.perf_counter()-start
    return value, {'wall_s':elapsed,'cpu_s':time.process_time()-cpu,'rss_mb':rss_mb()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--series-uid')
    parser.add_argument('--frames',type=int,default=5)
    parser.add_argument('--cycles',type=int,default=3)
    parser.add_argument('--size',type=int,default=512)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if min(args.frames,args.cycles,args.size)<1: parser.error('frames/cycles/size must be positive')
    report={'scope':'server action + synchronous Render; excludes websocket, browser decode/display',
            'platform':platform.platform(),'logical_cpus':os.cpu_count(),
            'cpu_model':next((s.split(':',1)[1].strip() for s in Path('/proc/cpuinfo').read_text().splitlines() if s.startswith('model name')), 'unknown'),'viewport':[args.size,args.size],'frames':args.frames,
            'initial_rss_mb':rss_mb(),'cycles':[],'render':{}}
    result,report['scan']=measure(lambda:scan_series(args.directory))
    series=select_series(result,args.series_uid)
    mpr=MprViewer(); volume=VolumeRenderer(Scene())
    scenes=[v.scene for v in mpr.viewers.values()]+[volume.scene]
    for scene in scenes: scene.render_window.SetSize(args.size,args.size)
    previous=None
    try:
        for cycle in range(args.cycles):
            data,loading=measure(lambda:VtkImage(load_series(series)))
            report['shape_zyx']=list(data.volume.data.shape)
            report['hu_buffer_mb']=data.volume.data.nbytes/1024**2
            mpr.set_input(data.image_data); volume.set_input(data.image_data)
            if cycle==0:
                for mode in ('slice','full_mip','slab_mip'):
                    mpr.set_projection(mode,10)
                    _,cold=measure(lambda:[s.render() for s in scenes[:3]])
                    samples=[]; cpu=time.process_time(); gpu_start=gpu_counters()
                    for i in range(args.frames):
                        start=time.perf_counter()
                        mpr.set_window_level(400+i,40)
                        low,high=mpr.plane_limits('axial')
                        mpr.set_plane_position('axial',low+(high-low)*(.4+.1*i/args.frames))
                        for s in scenes[:3]: s.render()
                        samples.append(time.perf_counter()-start)
                    report['render'][mode]={'first_frame_s':cold['wall_s'],'median_ms':float(np.median(samples)*1000),'p95_ms':float(np.percentile(samples,95)*1000),'fps':len(samples)/sum(samples),'cpu_percent_one_core':100*(time.process_time()-cpu)/sum(samples),'rss_mb':rss_mb()}
                    gpu_end=gpu_counters()
                    report['render'][mode]['gpu']=gpu_end
                    report['render'][mode]['gpu_render_busy_percent']=100*(gpu_end['render_ns']-gpu_start['render_ns'])/1e9/sum(samples) if gpu_end and gpu_start else None
                for mode in ('composite','mip'):
                    volume.set_settings(mode,1,(1,1,1),True)
                    _,cold=measure(volume.scene.render)
                    samples=[];cpu=time.process_time(); gpu_start=gpu_counters()
                    for i in range(args.frames):
                        start=time.perf_counter()
                        volume.scene.renderer.GetActiveCamera().Azimuth(3)
                        volume.scene.render()
                        samples.append(time.perf_counter()-start)
                    report['render'][mode]={'first_frame_s':cold['wall_s'],'median_ms':float(np.median(samples)*1000),'p95_ms':float(np.percentile(samples,95)*1000),'fps':len(samples)/sum(samples),'cpu_percent_one_core':100*(time.process_time()-cpu)/sum(samples),'rss_mb':rss_mb()}
                    gpu_end=gpu_counters()
                    report['render'][mode]['gpu']=gpu_end
                    report['render'][mode]['gpu_render_busy_percent']=100*(gpu_end['render_ns']-gpu_start['render_ns'])/1e9/sum(samples) if gpu_end and gpu_start else None
                report['opengl']='\n'.join(line for line in volume.scene.render_window.ReportCapabilities().splitlines() if any(k in line for k in ('vendor string','renderer string','version string')))
            else:
                for s in scenes: s.render()
            gc.collect()
            loading['steady_rss_mb']=rss_mb()
            loading['gpu']=gpu_counters()
            loading['previous_hu_released']=None if previous is None else previous() is None
            report['cycles'].append(loading)
            previous=weakref.ref(data.volume.data)
            del data
        mpr.close();volume.close();gc.collect()
        report['final_hu_released']=previous() is None
        report['after_close_rss_mb']=rss_mb()
        report['peak_rss_mb']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
        gpu=subprocess.run([shutil.which('nvidia-smi') or '/bin/false','--query-gpu=name,memory.used,utilization.gpu','--format=csv,noheader'],capture_output=True,text=True)
        report['nvidia_gpu']=gpu.stdout.strip() if gpu.returncode==0 else 'NVIDIA driver inaccessible; Intel DRM counters are reported separately; dedicated VRAM not applicable'
    finally:
        mpr.close();volume.close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='opengl'},indent=2))

if __name__=='__main__': main()

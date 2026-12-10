"""Prepare a source patch for EXACT Frigate v0.18.2; never edits a live server.

Run against a clean disposable source checkout with explicit target names.
Default is validation only. --apply changes that checkout, not a container.
"""
import argparse
import hashlib
from pathlib import Path
import re

UPSTREAM="cfa08c56b23d23280c3d0a218e5a43182c97445b"
CLASSIFIER="frigate/data_processing/real_time/custom_classification.py"
MAINTAINER="frigate/embeddings/maintainer.py"
OBJECTS="frigate/track/object_processing.py"
HELPER="frigate/util/hottub_evidence.py"
HASHES={
    CLASSIFIER:"9ccb7f323399819c9e86f04b1f02ebb17b60c7e1",
    MAINTAINER:"a91e162e7d3a4f66b1c1507ba0acf233a1c5b7f6",
    OBJECTS:"201a41b9dc6dc144c27004095daa65a1c7bcf895",
    "frigate/camera/state.py":"c94aa5654d1cb1b5d218b5585a5454c3d07b5ae3",
}

def blob_hash(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()

def replace(text,old,new):
    if text.count(old)!=1:
        raise ValueError("Unexpected upstream source anchor: "+old[:60])
    return text.replace(old,new,1)

def prepare(root,camera,model,zone):
    for value in (camera,model,zone):
        if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",value):
            raise ValueError("Provide exact MQTT-safe camera/model/zone names")
    src={}
    for path,expected in HASHES.items():
        data=(root/path).read_bytes()
        if blob_hash(data)!=expected:
            raise ValueError(f"Unexpected upstream file version: {path}")
        src[path]=data.decode()
    if (root/HELPER).exists():
        raise ValueError("Evidence helper already exists; use a clean checkout")
    c=src[CLASSIFIER]
    c=replace(c,"from frigate.util.builtin import EventsPerSecond, InferenceSpeed, load_labels",
        "from frigate.util.builtin import EventsPerSecond, InferenceSpeed, load_labels\nfrom frigate.util.hottub_evidence import ClassificationEvidence, TARGET_CAMERA, TARGET_MODEL")
    c=replace(c,"        self.state_history: dict[str, dict[str, Any]] = {}",
        "        self.state_history: dict[str, dict[str, Any]] = {}\n        self.htm_evidence = ClassificationEvidence()")
    c=replace(c,"        self.last_run = datetime.datetime.now().timestamp()\n        self.__build_detector()\n\n    def __build_detector(self) -> None:\n        model_path =",
        "        self.last_run = datetime.datetime.now().timestamp()\n        self.__build_detector()\n\n    def __build_detector(self) -> None:\n        self.htm_evidence.reset()\n        model_path =")
    c=replace(c,'self._enqueue_task(("classify", camera, now, resized_frame, crop_bgr))',
        'self._enqueue_task(("classify", camera, now, resized_frame, crop_bgr, frame_data.get("frame_time")))')
    c=replace(c,"            _, camera, timestamp, resized_frame, crop_bgr = task\n            self._classify_state(camera, timestamp, resized_frame, crop_bgr)",
        "            _, camera, timestamp, resized_frame, crop_bgr, frame_time = task\n            self._classify_state(camera, timestamp, resized_frame, crop_bgr, frame_time)")
    c=replace(c,"        crop_bgr: np.ndarray,\n    ) -> None:\n        if self.interpreter is None:\n            # When interpreter is None",
        "        crop_bgr: np.ndarray,\n        frame_time: float | None = None,\n    ) -> None:\n        if self.interpreter is None:\n            # When interpreter is None")
    c=replace(c,"        detected_state = self.labelmap[best_id]\n\n        if self._should_save_image",
        """        detected_state = self.labelmap[best_id]
        if camera == TARGET_CAMERA and self.model_config.name == TARGET_MODEL:
            evidence = self.htm_evidence.observe(
                camera, frame_time, detected_state, float(score),
                float(self.model_config.threshold), datetime.datetime.now().timestamp()
            )
            if evidence is not None:
                self._emit_result({
                    "type": "classification", "processor": "htm_state_evidence",
                    "model_name": self.model_config.name, "camera": camera,
                    "evidence": evidence,
                })

        if self._should_save_image""")
    m=src[MAINTAINER]
    m=replace(m,"camera, frame_name, _, _, motion_boxes, _ = data","camera, frame_name, frame_time, _, motion_boxes, _ = data")
    m=replace(m,'{"camera": camera, "motion": motion_boxes}, yuv_frame',
        '{"camera": camera, "motion": motion_boxes, "frame_time": frame_time}, yuv_frame')
    m=replace(m,'                elif result["processor"] == "object":',
        """                elif result["processor"] == "htm_state_evidence":
                    self.requestor.send_data(
                        f"{result['camera']}/classification/{result['model_name']}/htm_evidence",
                        json.dumps(result["evidence"], separators=(",", ":")),
                    )
                elif result["processor"] == "object":""")
    o=src[OBJECTS]
    o=replace(o,"from frigate.util.image import SharedMemoryFrameManager",
        "from frigate.util.image import SharedMemoryFrameManager\nfrom frigate.util.hottub_evidence import OccupancyEvidence, TARGET_CAMERA, TARGET_ZONE")
    o=replace(o,"        self.camera_states: dict[str, CameraState] = {}",
        "        self.camera_states: dict[str, CameraState] = {}\n        self.htm_occupancy = OccupancyEvidence()")
    o=replace(o,"            # publish info on this frame",
        """            # Additional opt-in evidence, without changing existing counts.
            if camera == TARGET_CAMERA and camera_state.current_frame_time == frame_time:
                zone_config = camera_config.zones.get(TARGET_ZONE)
                enabled = (
                    camera_config.detect.enabled
                    and "person" in camera_config.objects.track
                    and zone_config is not None and zone_config.enabled
                    and (not zone_config.objects or "person" in zone_config.objects)
                )
                evidence = self.htm_occupancy.observe(
                    frame_time, tracked_objects, TARGET_ZONE, enabled,
                    datetime.datetime.now().timestamp()
                )
                if evidence is not None:
                    self.dispatcher.publish(
                        f"{camera}/zone/{TARGET_ZONE}/htm_evidence",
                        json.dumps(evidence, separators=(",", ":")), retain=False
                    )

            # publish info on this frame""")
    helper=Path(__file__).with_name("frigate_evidence_producer.py").read_text()
    helper+=f"\nTARGET_CAMERA = {camera!r}\nTARGET_MODEL = {model!r}\nTARGET_ZONE = {zone!r}\n"
    output={CLASSIFIER:c,MAINTAINER:m,OBJECTS:o,HELPER:helper}
    for path,content in output.items():
        compile(content,path,"exec")
    return output

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout",type=Path)
    parser.add_argument("--camera",required=True)
    parser.add_argument("--model",required=True)
    parser.add_argument("--zone",required=True)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    changes=prepare(args.checkout,args.camera,args.model,args.zone)
    for path,content in changes.items():
        if args.apply:
            (args.checkout/path).write_text(content)
        print(("Prepared " if args.apply else "Validated ")+path)
    if not args.apply:
        print("No source files modified; use --apply only on a disposable checkout.")

if __name__=="__main__":
    main()

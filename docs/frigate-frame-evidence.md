# Fresh Frigate evidence (optional source patch; not deployed)

The installed source version was identified as Frigate 0.18.2. Its ordinary state classifier only emits a verified state change after three matching detections. Repeated HA state reports and API camera-health statistics cannot attest to a fresh classification. The existing lid and people entities do not carry source frame timestamps. A timestamp synthesized from last_reported or current time would not fix this.

The separate patch kit targets the exact upstream v0.18.2 source revision cfa08c56b23d23280c3d0a218e5a43182c97445b, with blob checks on all relevant files. It refuses modified versions. It adds optional evidence topics only for the explicitly chosen camera, classification model and zone, without altering ordinary topics, training behavior, configuration, or detector thresholds. State evidence carries the actual source frame timestamp through the classification queue, requires three consecutive high-confidence matching classifications with bounded gaps, emits unknown during re-verification, and resets on model reload. Occupancy evidence uses processed camera frames, enabled person tracking and a configured enabled zone. Stationary people count. Ambiguous or out-of-zone person candidates suppress a clear result rather than asserting absence. The timestamp must come from a readable current frame, not reception or publication. Missing, stale, out-of-order or disabled inputs never manufacture positive evidence. Neither output is proof of human presence/absence; actual detector/zone/lighting acceptance remains essential.

## Preparing a separate source build

Use a disposable clean source checkout, not the running add-on or container filesystem:

    git clone --branch v0.18.2 https://github.com/blakeblackshear/frigate.git
    python scripts/prepare_frigate_evidence.py ./frigate --camera CAMERA --model MODEL --zone ZONE
    python scripts/prepare_frigate_evidence.py ./frigate --camera CAMERA --model MODEL --zone ZONE --apply

The first command after clone validates without editing. The second writes the four source files to that checkout. Exact names must match Frigate configuration and topic casing. A custom Frigate image/add-on build, normal Frigate test suite, restart and rollback to the existing image are separate deployment work. The source-contract CI verifies the pinned source anchors, compile compatibility and helper import, not a complete running Frigate instance. The patch is not part of the Manager installation ZIP and has not been applied to the live Frigate server.

## HA configuration after source acceptance

Configure two MQTT sensors whose **state** contains the complete JSON message. Do not split state and timestamp into separate MQTT subscriptions/attributes. For example (replace all placeholders, including topic prefix):

    mqtt:
      sensor:
        - name: "Spa lid frame evidence"
          state_topic: "frigate/CAMERA/classification/MODEL/htm_evidence"
          expire_after: 90
        - name: "Spa people frame evidence"
          state_topic: "frigate/CAMERA/zone/ZONE/htm_evidence"
          expire_after: 90

The messages contain only version, kind, frame epoch seconds and state: no images, personal identities or bounding boxes. The Manager options allow the new sensors to be selected separately from the existing lid and occupancy entities. Both sources must agree in meaning. A configured packet with malformed, unknown, stale or conflicting evidence fails closed and cannot fall back to the ordinary cached entity. The original 90-second maximum age and automatic session continuity intervals remain unchanged. Explicit MQTT source/broker trust and correct topic identity must be reviewed before commissioning. The ordinary activity/calibration displays remain unchanged. No changes to live sensors or controls are required just to install the Manager preview.

## Acceptance boundary

Verify the actual MQTT message schema/clock, classification interval at most 30 seconds, confidence and model/zone coverage, source expiry, detector and camera shutdown, stale replay, a person entering/leaving, and opening/closing the lid before relying on these sensors. Keep existing heating and notification controls in place. A stock Frigate image cannot supply these evidence topics. If custom Frigate deployment is impractical, choose an independently timestamped physical lid and occupancy source instead. No commissioning or automatic control is authorized by this patch.

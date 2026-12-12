# Fresh Frigate evidence (optional source patch; not deployed)

The installed source version was identified as Frigate 0.18.2. Its ordinary state classifier only emits a verified state change after three matching detections. Repeated HA state reports and API camera-health statistics cannot attest to a fresh classification. The existing lid and people entities do not carry source frame timestamps. A timestamp synthesized from last_reported or current time would not fix this.

The separate patch kit targets the exact upstream v0.18.2 source revision cfa08c56b23d23280c3d0a218e5a43182c97445b, with blob checks on all relevant files. It refuses modified versions. It adds optional evidence topics only for the explicitly chosen camera, classification model and zone, without altering ordinary topics, training behavior, configuration, or detector thresholds. State evidence carries the actual source frame timestamp through the classification queue, requires three consecutive high-confidence matching classifications with bounded gaps, emits unknown during re-verification, and resets on model reload. Occupancy evidence uses processed camera frames, enabled person tracking and a configured enabled zone. Stationary people count. Ambiguous or out-of-zone person candidates suppress a clear result rather than asserting absence. The timestamp must come from a readable current frame, not reception or publication. Missing, stale, out-of-order or disabled inputs never manufacture positive evidence. Neither output is proof of human presence/absence; actual detector/zone/lighting acceptance remains essential.

## Private configuration preflight

Before modifying a source checkout, export the resolved configuration JSON from the existing Frigate server's authenticated/local `/api/config` endpoint into a private temporary file. Use the resolved API response, not raw YAML (defaults and inherited settings must already be resolved). Keep this file local; it can contain sensitive connection information. Do not commit, upload or print the source configuration.

Run the standard-library checker without cloning or changing Frigate:

    python scripts/prepare_frigate_evidence.py --config-json ./private-config.json --check-config-only --camera CAMERA --model MODEL --zone ZONE

The checker confirms enabled MQTT, exact case-sensitive camera/model/zone identities, enabled detection with person tracking, a unique zone owner, a state classifier on that camera, periodic classification every 1–30 seconds and a valid confidence threshold. It outputs only the selected names, timing/threshold settings and two exact MQTT topics (including the actual configured prefix). It deliberately rejects a shared zone or a camera/model mismatch because the current patch targets one camera. It does not prove source freshness, detector accuracy, configuration trust or physical acceptance.

Pass the same `--config-json` option when validating and applying the patch to a disposable source checkout below. Any configuration error stops the preparation before writing source files. The exact source blob checks are still independent and mandatory. Remove the private JSON when finished; never include it in a patch, image build context or repository.

## Preparing a separate source build

Use a disposable clean source checkout, not the running add-on or container filesystem:

    git clone --branch v0.18.2 https://github.com/blakeblackshear/frigate.git
    python scripts/prepare_frigate_evidence.py ./frigate --config-json ./private-config.json --camera CAMERA --model MODEL --zone ZONE
    python scripts/prepare_frigate_evidence.py ./frigate --config-json ./private-config.json --camera CAMERA --model MODEL --zone ZONE --apply

The first command after clone validates without editing. The second writes the four source files to that checkout. Exact names must match Frigate configuration and topic casing. A custom Frigate image/add-on build, normal Frigate test suite, restart and rollback to the existing image are separate deployment work. The source-contract CI verifies the pinned source anchors, compile compatibility and helper import, not a complete running Frigate instance. The patch is not part of the Manager installation ZIP and has not been applied to the live Frigate server.

## Prepare a verified overlay for an existing Docker deployment

For an existing official Frigate Docker image, rebuilding its full dependency stack is unnecessary. The separate `scripts/prepare_frigate_image.py` utility prepares a four-file overlay on the installed immutable official image digest. It requires the private resolved configuration check and exact upstream source blob hashes, and does not run Docker or modify a live service.

On the Frigate host, identify the actual existing container and inspect its immutable image ID and repository digests (do not dump the container environment or full inspection JSON):

    docker inspect --format '{{.Image}}' YOUR_EXISTING_FRIGATE_CONTAINER
    docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' YOUR_IMAGE_ID

Choose the matching `ghcr.io/blakeblackshear/frigate@sha256:...` digest from that installed image, not a moving stable tag. Preserve the current architecture and GPU/detector variant; if an official digest is unavailable, stop rather than silently choose a different base image. The pinned source checkout must be clean, with the original four source hashes and no evidence helper.

    python scripts/prepare_frigate_image.py ./frigate --config-json ./private-config.json --output ./htm-overlay-context --base-image 'ghcr.io/blakeblackshear/frigate@sha256:REPLACE_WITH_64_HEX_DIGEST' --camera CAMERA --model MODEL --zone ZONE

The output directory must not exist and must be outside the upstream checkout. It contains only generated overlay files, a Dockerfile, source verification code, a redacted manifest and an allowlisting .dockerignore; it never copies the private configuration. Inspect the manifest and chosen camera/model/zone. The Dockerfile checks the actual original installed-image source bytes, not only the checkout, then verifies and compiles the patched files and smoke-tests the standalone helper. It inherits the original image's entrypoint, dependencies and configuration and copies only the four checked Python files into the final stage.

Build separately, using the same platform as the installed image:

    docker build --network=none --pull=false -t frigate-htm-evidence:0.18.2-local ./htm-overlay-context

This builds a candidate image only; it does not start, stop or replace a container. If a build fails, do not bypass the source or digest checks. The automated source-contract tests compare generated overlay bytes with a pinned upstream checkout; they do not certify the user's actual Docker image or detector runtime.

Before deployment, back up the existing compose configuration, config directory, database and trained models, retain the original image/digest, and verify the migration/rollback procedure and maintenance window. Do not run a second live instance on the same writable config/database, cameras, MQTT topic prefix or device allocations. Preserve existing mounts, network, GPU access, environment, health checks and other cameras. Changing only the image reference in a separately reviewed copy of the deployment and reverting to the original reference provides a narrow rollback path. No automatic image swap, container restart or camera setting change is implemented. The actual build, source/clock tests and live model/zone acceptance are still required.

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

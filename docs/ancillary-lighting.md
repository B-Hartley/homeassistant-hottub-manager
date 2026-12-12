# Ancillary lighting and scope correction
The user confirmed there is no controllable shower. Shower activation is excluded from commissioning. Optional future observation of Moen Flo water flow may help characterize post-bathing activity, but cannot prove shower use and must not control the water valve or authorize heating.

The lighting foundation proposes a one-flash accepted Use Now acknowledgement and two flashes for confirmed finish commands. It skips an already illuminated or occupied tub, including unknown occupancy. Patio exit lighting is proposed for five minutes after confirmed use ends, only when dark and initially off. It may switch off only if the integration still owns the light state; manual override, unknown state or disabling relinquishes ownership. On reload the pure intent does not assume ownership. The HA adapter must verify command context and actual state, implement durable event deduplication and handle expiry/restart recovery before activation. No live services are registered. These flash counts are proposed conventions; legacy Friday rollover used two flashes and other rollover used one. Native filtration, manual pumps and hardware protection stay with Spa Client.

The dev.39 read-only adapter and companion Spa Client dev4 packet fields now establish physical light channel identity and sampled state. Unknown/optimistic state is not an acknowledgement. A shared patio group also controlled by motion or manual actions must not have a second independent off timer; route exit requests through one reviewed garden-light owner. Actual flash execution, durable event receipts and ownership/recovery acceptance remain outstanding. See [dev.39 preview notes](dev39-preview.md).


Dev.40 implements the bounded, dormant flash runner, pinned service transport and durable receipt journal. It requires a separate reviewed authorization callback for every edge, source/physical/cache agreement and fresh post-send readback. A partially completed sequence remains unresolved; do not perform a compensating off or replay on restart. A single owner, real activity evidence, explicit recovery review and live supervised acceptance remain prerequisites for connecting it. See [dev.40 preview notes](dev40-preview.md).

## dev.41 supervised light commissioning

Separate opt-in, explicit administrator preparation and confirmed execution, with source-bound unresolved journal and no-write review. Keep disabled during ordinary observation. See [dev.41 preview notes](dev41-preview.md). Installed physical acceptance and automatic lighting remain outstanding.

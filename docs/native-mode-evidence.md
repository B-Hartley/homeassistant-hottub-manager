# Native operating mode evidence

Spa Client 3.4.1.dev2 supplies the accepted packet's native operating mode. Hot Tub Manager must not override native Rest, Ready in Rest, Hold, Standby, priming or unknown operation. Explicit non-Ready modes suppress economic planning and shadow objectives, and invalidate supervised evidence. The HA transport checks native Ready again immediately before dispatch, independently of prior evidence. Legacy clients can still observe but cannot pass supervised native-mode evidence or commissioning readiness. No native mode or filtration setting is changed by the manager.

Actual installed-runtime packet flag behavior must be checked before commissioning. The conservative mode decoder is based on documented flags in Spa Client and does not assume unrecognized flags represent normal operation.

# Kubernetes probes

## Liveness probe
The kubelet restarts a container when its liveness probe fails. It should detect deadlocks, not slow startup.

## Readiness probe
A pod that fails its readiness probe is removed from service endpoints but keeps running. This protects users during warm-up and temporary overload.

## Startup probe
A startup probe delays the other probes until a slow application has finished booting, which avoids restart loops on heavy services.

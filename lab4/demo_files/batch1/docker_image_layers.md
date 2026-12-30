# Docker image layers

## How layers work
Every instruction in a Dockerfile that changes the filesystem creates a read-only layer. Layers are content-addressed and shared between images, which saves disk space and download time.

## Build cache
Docker reuses a cached layer when the instruction and its inputs are unchanged. Place rarely changing steps, such as installing dependencies, before frequently changing steps, such as copying source code.

## Keeping images small
Multi-stage builds copy only the final artifacts into a slim runtime image. Combining related commands into one RUN instruction avoids storing deleted files in lower layers.

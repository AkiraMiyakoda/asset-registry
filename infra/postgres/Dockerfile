FROM postgres:18.7-bookworm@sha256:d010eedf02d9fddccef1645e12d6ea4154b2b412606e130bc2149740613fcbc0

COPY --chmod=755 init-roles.sh /docker-entrypoint-initdb.d/10-init-roles.sh

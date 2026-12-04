FROM public.ecr.aws/docker/library/python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends munge slurmctld slurmd slurm-client procps \
    && rm -rf /var/lib/apt/lists/*
COPY duty-slurm-start.sh /lab/start.sh
COPY duty-slurm-train.py /lab/train.py
ENTRYPOINT ["sh", "/lab/start.sh"]

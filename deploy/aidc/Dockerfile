FROM python:3.11-slim-bookworm
WORKDIR /build
COPY deploy/aidc/requirements.lock /build/requirements.lock
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml setup.py README.md LICENSE OPEN_SOURCE_SOFTWARE_NOTICE.md ./
COPY aidc_swarm aidc_swarm
RUN test -s aidc_swarm/api/assets/console.js && test -s aidc_swarm/api/assets/console.css
RUN pip install --no-cache-dir --no-build-isolation --no-deps . && useradd -m -u 1000 app && install -d -o app -g app -m 700 /data
# Old approved stdio bindings name this interpreter in their signed configuration.
RUN mkdir -p /opt/workswarm/venv/bin && ln -s /usr/local/bin/python /opt/workswarm/venv/bin/python
COPY deploy/aidc/snapshot.py deploy/aidc/bootstrap.py /opt/aidc/
USER app
WORKDIR /data
ENV AIDC_DATA_DIR=/data AIDC_IDENTITIES_FILE=/data/identities.json
EXPOSE 8080
ENTRYPOINT ["aidc-swarm","serve","--host","0.0.0.0"]

ARG WORKSWARM_IMAGE=workswarm-lima:0.2.9
FROM ${WORKSWARM_IMAGE}
USER root
WORKDIR /opt/aidc
COPY jiuwenswarm /opt/aidc/jiuwenswarm
COPY deploy/aidc/bootstrap.py deploy/aidc/snapshot.py /opt/aidc/
COPY deploy/aidc/ui /opt/aidc/jiuwenswarm/server/aidc/assets
RUN python -c "import importlib.metadata as m; assert m.version('openjiuwen') == '0.1.21' and m.version('openjiuwen-agent-gateway') == '0.1.0'" && mkdir -p /data && chown app:app /data && chmod 700 /data
USER app
WORKDIR /data
ENV PYTHONPATH=/opt/aidc JIUWENSWARM_DATA_DIR=/data AIDC_IDENTITIES_FILE=/data/identities.json
EXPOSE 8080
ENTRYPOINT ["python","-m","uvicorn","jiuwenswarm.server.aidc.app:create_app","--factory","--no-access-log","--host","0.0.0.0","--port","8080"]

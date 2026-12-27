FROM python:3.11-slim-bookworm
LABEL org.opencontainers.image.title="栖信 · NesTask" \
      org.opencontainers.image.source="https://github.com/formqi/nestask"
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    NEST_DATA=/data NEST_ROOT=/workspace NEST_HOST=0.0.0.0 NEST_PORT=18762 \
    HOME=/data LANG=C.UTF-8 TZ=Asia/Shanghai
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates git openssh-client iproute2 procps curl libstdc++6 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 nestask && useradd -M -d /data -u 10001 -g 10001 nestask \
    && install -d -m 700 -o nestask -g nestask /data /workspace
WORKDIR /opt/nestask
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY fnos/app/server fnos/app/server
COPY linux/run.py linux/run.py
USER 10001:10001
EXPOSE 18762
VOLUME ["/data","/workspace"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD ["python","-c","import urllib.request as u; assert u.urlopen('http://127.0.0.1:18762/',timeout=4).status==200"]
ENTRYPOINT ["python","-B","/opt/nestask/linux/run.py"]
CMD ["serve"]

FROM python:3.13-slim
RUN useradd -m app
USER app
WORKDIR /home/app
COPY --chown=app requirements.txt app.py index.html ./
COPY --chown=app static ./static
RUN python -m venv venv && venv/bin/pip install --no-cache-dir -r requirements.txt
ENV YT_ONLINE=1
# Pri štarte sa aktualizuje yt-dlp, lebo YouTube sa často mení
CMD ["sh", "-c", "venv/bin/pip install -q -U --no-cache-dir -r requirements.txt; exec venv/bin/python app.py"]

FROM python:3.12-slim

# Hugging Face Spaces requires running as non-root uid 1000 on port 7860
RUN useradd -m -u 1000 user
USER user
WORKDIR /home/user/app

COPY --chown=user server.py ./
COPY --chown=user monopoly ./monopoly
COPY --chown=user web ./web

ENV PYTHONUNBUFFERED=1 \
    MONOPOLY_CLOUD=1 \
    PORT=7860

EXPOSE 7860

CMD ["python", "-u", "server.py", "--cloud"]

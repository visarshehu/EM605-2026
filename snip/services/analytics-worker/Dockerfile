# analytics-worker: works, but is far from production quality. Improve it.
FROM python:3.12

COPY . /app
WORKDIR /app
RUN pip install -r requirements.txt
RUN pip install pytest black ipython

CMD python -m app.main

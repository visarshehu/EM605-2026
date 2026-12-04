# cleanup job: works, but is far from production quality. Improve it.
FROM python:3.12

COPY . /app
WORKDIR /app
RUN pip install -r requirements.txt

CMD python -m app.main

# links service: works, but is far from production quality. Improve it.
FROM python:3.12

WORKDIR /app
COPY . .
RUN pip install -r requirements.txt

ENV DB_HOST=links-db
ENV DB_NAME=links
ENV DB_USER=snip
ENV DB_PASSWORD=snip123

EXPOSE 8000
CMD uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

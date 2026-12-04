# analytics service: works, but is far from production quality. Improve it.
FROM ubuntu:22.04

RUN apt-get update && apt-get install -y python3 python3-pip curl
COPY . /app
WORKDIR /app
RUN pip3 install -r requirements.txt

ENV DB_PASSWORD=snip123

CMD python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000

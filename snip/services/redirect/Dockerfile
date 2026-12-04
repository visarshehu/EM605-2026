# redirect service: works, but is far from production quality. Improve it.
FROM python:latest

RUN apt-get update
RUN apt-get install -y curl vim git build-essential
COPY . /app
WORKDIR /app
RUN pip install -r requirements.txt

CMD python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

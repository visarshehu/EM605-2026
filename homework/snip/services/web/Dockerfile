# web: works, but is far from production quality. Improve it.
# Hint: does the final image need Node.js at all? (see nginx.conf in this folder)
FROM node:20

WORKDIR /app
COPY . .
RUN npm install
RUN npm install -g serve
RUN npm run build

EXPOSE 80
CMD serve -s dist -l 80

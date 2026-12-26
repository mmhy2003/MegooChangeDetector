# The browser that opens the pages being watched. Its version has to match Playwright in backend/pyproject.toml.
FROM mcr.microsoft.com/playwright:v1.66.1-noble
RUN npm install --global --no-audit --no-fund playwright@1.66.1
ENV NODE_PATH=/usr/local/lib/node_modules
COPY server.js /server.js
USER pwuser
WORKDIR /home/pwuser
CMD ["node", "/server.js"]

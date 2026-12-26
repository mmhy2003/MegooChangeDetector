# The browser that opens the pages being watched. Its version has to match Playwright in backend/pyproject.toml.
FROM mcr.microsoft.com/playwright:v1.66.1-noble
RUN npm install --global --no-audit --no-fund playwright@1.66.1
USER pwuser
WORKDIR /home/pwuser
# The path is a secret. Pages run inside this container and could otherwise take over the browser.
# It would be the first line of the log, so only errors are shown.
CMD ["sh", "-c", "exec playwright run-server --port 3000 --host 0.0.0.0 --path \"/${BROWSER_KEY:?}\" > /dev/null"]

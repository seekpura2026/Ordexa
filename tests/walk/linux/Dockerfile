# 在 Linux 里走一遍用的环境：Python、Node、Chromium、一个本机 PostgreSQL。里面没有 Docker。
FROM mcr.microsoft.com/playwright:v1.66.1-noble
RUN apt-get update && apt-get install -y --no-install-recommends python3 git postgresql && rm -rf /var/lib/apt/lists/* \
 && npm install -g pnpm@12.30.1
RUN git config --system user.name walk && git config --system user.email walk@localhost && git config --system --add safe.directory '*'
WORKDIR /repo

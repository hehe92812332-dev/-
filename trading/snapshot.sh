#!/bin/sh
# 실시간 기록(live/, git 제외)을 커밋용 data/ 로 복사. 점검·마감 커밋 직전에 실행.
cd "$(dirname "$0")" && mkdir -p data/minute data/news data/logs && \
cp live/minute/*.csv data/minute/ 2>/dev/null; cp live/news/*.csv data/news/ 2>/dev/null; cp live/logs/*.csv data/logs/ 2>/dev/null; true

#!/bin/bash
DOMAIN="jpoutpost"
TOKEN="926b549b-2c10-4e0a-8217-c58cc9a028e7"
curl -s "https://www.duckdns.org/update?domains=${DOMAIN}&token=${TOKEN}&ip=" > ~/outpost/ddns/update.log

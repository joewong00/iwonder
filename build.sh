#!/bin/sh
# Build command for Cloudflare Pages (output folder: public).
# CF_PAGES_URL looks like https://<deploy-id>.<project>.pages.dev. Dropping the
# deploy id gives the site's real address, whatever the project is called.
set -e
hugo --minify --baseURL "https://${CF_PAGES_URL#*.}/"

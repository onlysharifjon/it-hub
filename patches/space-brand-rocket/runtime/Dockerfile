FROM minar/space-web:6a2d7ca
USER root
RUN rm -rf /app/dist
COPY --chown=node:node dist /app/dist
USER node

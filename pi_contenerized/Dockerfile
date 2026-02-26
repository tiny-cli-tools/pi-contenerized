FROM node:20-bookworm-slim

# Install git (and openssh-client for SSH-based git access)
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates openssh-client \
 && rm -rf /var/lib/apt/lists/*

# Run as the non-root 'node' user provided by the official image
USER node
WORKDIR /home/node

RUN git config --global user.email "pi-agent@localhost" \
 && git config --global user.name "Pi"

# Install global npm packages into the user's home (not system-wide)
ENV NPM_CONFIG_PREFIX=/home/node/.npm-global
ENV PATH=/home/node/.npm-global/bin:$PATH
ENV npm_config_update_notifier=false

# Install the CLI
RUN npm install -g @mariozechner/pi-coding-agent \
 && npm cache clean --force

# Default: drop into a shell so you can run commands / inspect
CMD ["bash"]

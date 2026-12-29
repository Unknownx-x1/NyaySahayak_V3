FROM node:22-alpine
WORKDIR /repo
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/package.json
COPY packages/ui/package.json packages/ui/package.json
COPY packages/design-tokens/package.json packages/design-tokens/package.json
RUN npm ci --ignore-scripts || npm install --ignore-scripts
COPY . .
RUN npm run build:tokens && npm run build:web
WORKDIR /repo/apps/web
CMD ["npm", "start"]

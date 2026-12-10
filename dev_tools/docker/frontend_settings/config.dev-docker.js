// Deployment configuration for the participant frontend in Docker-based
// development. Copied over frontend/src/js/config.js by docker-compose.dev.yml.
export const config = {
  // Same origin as the app (nginx proxies /tud_backend/ to the backend).
  apiBaseUrl: '/tud_backend/api',

  // Locales ship inside the app (src/locales/).
  localesUrl: new URL('../locales/', import.meta.url).href,

  // Help screenshots (src/assets/help/), resolved like localesUrl.
  assetsUrl: new URL('../assets/', import.meta.url).href,

  supportedLanguages: ['de', 'en', 'sv'],
  defaultLanguage: 'de',

  // Safety net for an imported legacy config that still defines a second
  // timeline: 'ignore' shows only the resolved timeline.
  multiTimelinePolicy: 'ignore',

  studyName: null,
  participantId: null,

  // Address shown in the startup-failure panel (email or URL).
  supportContact: null,
};

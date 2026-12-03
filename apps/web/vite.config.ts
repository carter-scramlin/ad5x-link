import {defineConfig} from 'vitest/config';
import react from '@vitejs/plugin-react';
export default defineConfig({plugins:[react()],server:{proxy:{'/api':process.env.API_PROXY_TARGET || 'http://127.0.0.1:8000'}},test:{exclude:['e2e/**','node_modules/**'],environment:'jsdom',setupFiles:['./src/test-setup.ts']}});

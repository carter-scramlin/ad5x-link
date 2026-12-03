import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'e2e',use:{headless:true,launchOptions:{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}},reporter:'list'});

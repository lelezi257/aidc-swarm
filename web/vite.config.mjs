import {defineConfig} from 'vite';
import svgr from 'vite-plugin-svgr';
export default defineConfig({
  plugins:[svgr()], esbuild:{jsx:'automatic'}, define:{'process.env.NODE_ENV':'"production"'},
  build:{outDir:'../aidc_swarm/api/assets',emptyOutDir:false,cssCodeSplit:false,lib:{entry:'src/App.tsx',formats:['iife'],name:'AIDCSwarm',fileName:()=> 'console.js',cssFileName:'console'}}
});

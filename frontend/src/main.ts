import { mount } from 'svelte';
import './styles/app.css';
// Every screen registers itself with the shell on import.
import './screens';
import App from './App.svelte';
import { app } from '$lib/app.svelte';

mount(App, { target: document.getElementById('app')! });
app.boot();

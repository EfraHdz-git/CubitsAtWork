// src/App.tsx
import { useState } from 'react';
import { CircuitResponse } from './services/api';
import Header from './components/Header';
import Layout from './components/Layout';
import './App.css';

function App() {
  const [circuitData, setCircuitData] = useState<CircuitResponse | null>(null);

  return (
    <div className="app-wrapper">
      <div className="app-content-section">
        <Header />
        <div className="content-wrapper">
          <main className="app-main">
            <Layout circuitData={circuitData} setCircuitData={setCircuitData} />
          </main>
        </div>
      </div>
    </div>
  );
}

export default App;

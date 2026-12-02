import { useEffect, useState } from "react";

export default function App() {
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    fetch("/api/health")
      .then((response) => (response.ok ? "ok" : "down"))
      .catch(() => "down")
      .then(setStatus);
  }, []);

  return (
    <main>
      <h1>GreenLoop</h1>
      <p>API: {status}</p>
    </main>
  );
}

export async function post(path, version, data, signal) {
  const response = await fetch(`./api/${path}`, {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...data, ...version }),
  });
  return checked(response);
}

export async function checked(response) {
  if (response.ok) return response;
  const result = await response.json();
  const error = new Error(
    result.error || "The editor could not complete this action.",
  );
  error.status = response.status;
  throw error;
}

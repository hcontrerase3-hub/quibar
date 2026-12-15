import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import TouchKeyboard from "./touch-keyboard";

afterEach(cleanup);

test("escribe en español con ñ, mayúsculas temporales, números, tildes y acciones", () => {
  const keys: string[] = [];
  const onBackspace = vi.fn();
  const onSubmit = vi.fn();
  const onClose = vi.fn();

  render(
    <TouchKeyboard
      title="Pregúntale a Quíbar"
      submitLabel="Preguntar"
      onKey={(ch) => keys.push(ch)}
      onBackspace={onBackspace}
      onSubmit={onSubmit}
      onClose={onClose}
    />,
  );

  // Minúsculas y ñ
  fireEvent.click(screen.getByRole("button", { name: "ñ" }));
  expect(keys).toEqual(["ñ"]);

  // Shift temporal: primera letra en mayúscula, luego vuelve a minúscula
  fireEvent.click(screen.getByRole("button", { name: "Mayúsculas" }));
  fireEvent.click(screen.getByRole("button", { name: "Q" }));
  fireEvent.click(screen.getByRole("button", { name: "u" }));
  expect(keys).toEqual(["ñ", "Q", "u"]);

  // Cambio a números y tildes (?123)
  fireEvent.click(screen.getByRole("button", { name: "Números y tildes" }));
  fireEvent.click(screen.getByRole("button", { name: "í" }));
  fireEvent.click(screen.getByRole("button", { name: "6" }));
  expect(keys).toEqual(["ñ", "Q", "u", "í", "6"]);

  // Volver a letras
  fireEvent.click(screen.getByRole("button", { name: "Letras" }));
  expect(screen.getByRole("button", { name: "ñ" })).toBeTruthy();

  // Acciones: Espacio, Borrar, Preguntar, Cerrar
  fireEvent.click(screen.getByRole("button", { name: "Espacio" }));
  fireEvent.click(screen.getByRole("button", { name: "Borrar" }));
  fireEvent.click(screen.getByRole("button", { name: "Preguntar" }));
  fireEvent.click(screen.getByRole("button", { name: "Cerrar teclado" }));

  expect(keys.at(-1)).toBe(" ");
  expect(onBackspace).toHaveBeenCalledTimes(1);
  expect(onSubmit).toHaveBeenCalledTimes(1);
  expect(onClose).toHaveBeenCalledTimes(1);
});

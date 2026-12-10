/**
 * Asistente con acciones: forma de las respuestas del servidor (y de la demo).
 *
 * El backend interpreta la frase y responde uno de estos tipos. Solo `proposal` trae una tarjeta, y la acción
 * de esa tarjeta se ejecuta únicamente cuando la persona la confirma (`confirm`). Las búsquedas no cambian datos.
 */
import type { AssistantResult, ID, ISODateTime } from './types';

export interface AssistantCardDetail {
  label: string;
  value: string;
}

/** Tarjeta de confirmación: qué se va a hacer, sobre qué, cuándo, cuánto y qué pasa después. */
export interface AssistantCard {
  id: ID;
  action: string;
  title: string;
  details: AssistantCardDetail[];
  /** Monto en COP que involucra la acción, o null si no hay dinero de por medio. */
  amount: number | null;
  consequences: string[];
  confirmLabel: string;
  /** Solo las acciones de pago van a Wompi al confirmar. */
  checkout: boolean;
  expiresAt: ISODateTime;
}

export interface AssistantOption {
  label: string;
  /** Identificador firmado por el servidor. Se devuelve tal cual para continuar la conversación. */
  pick: string;
}

export type AssistantReply =
  | { type: 'message'; message: string; tone?: 'info' | 'error' }
  | ({ type: 'search' } & AssistantResult)
  | { type: 'clarify'; message: string; draftToken: string }
  | { type: 'options'; message: string; draftToken: string; options: AssistantOption[] }
  | { type: 'proposal'; message: string; card: AssistantCard };

export type ConfirmOutcome =
  | { type: 'done'; message: string }
  | { type: 'checkout'; message: string; checkoutUrl: string };

export interface AssistantMessageInput {
  text: string;
  /** Borrador que devolvió la respuesta anterior, si la conversación quedó a medias. */
  draftToken?: string | null;
  /** Opción que eligió la persona (texto de la opción aparte, en `text`). */
  pick?: string | null;
}

import { useState, createContext, useContext } from "react";
import { CheckCircle, XCircle, Info } from "lucide-react";

const ToastContext = createContext();
// eslint-disable-next-line react-refresh/only-export-components
export function useToast() { return useContext(ToastContext); }

const icons = {
  success: <CheckCircle size={14} />,
  error:   <XCircle    size={14} />,
  info:    <Info       size={14} />,
};

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);

  const addToast = (message, type = "info") => {
    const id = Date.now();
    setToasts(prev => [...prev, { id, message, type }]);
    setTimeout(() => setToasts(prev => prev.filter(t => t.id !== id)), 4500);
  };

  return (
    <ToastContext.Provider value={{
      success: m => addToast(m, "success"),
      error:   m => addToast(m, "error"),
      info:    m => addToast(m, "info"),
    }}>
      {children}
      <div className="toast-container">
        {toasts.map(t => (
          <div key={t.id} className={`toast toast-${t.type}`}>
            {icons[t.type]}
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

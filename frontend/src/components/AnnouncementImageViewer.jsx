import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import client from "../api/client";

const MIN_ZOOM = 0.5;
const MAX_ZOOM = 4;
const ZOOM_STEP = 0.25;

export default function AnnouncementImageViewer({ images, imageUrl }) {
  const galleryImages = Array.isArray(images)
    ? images.filter((image) => image?.image_url)
    : [];
  const imageList = galleryImages.length
    ? galleryImages
    : imageUrl
      ? [{ id: imageUrl, filename: "Announcement image", image_url: imageUrl }]
      : [];
  const [isOpen, setIsOpen] = useState(false);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [imageSource, setImageSource] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [zoom, setZoom] = useState(1);
  const closeButton = useRef(null);
  const currentImage = imageList[currentIndex] || null;

  useEffect(() => {
    if (currentIndex >= imageList.length) setCurrentIndex(0);
  }, [currentIndex, imageList.length]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const previousOverflow = document.body.style.overflow;
    const previousFocus = document.activeElement;
    document.body.style.overflow = "hidden";
    closeButton.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus?.();
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen || !currentImage) return undefined;
    let active = true;
    let objectUrl = "";
    setImageSource("");
    setLoading(true);
    setError("");

    client.get(currentImage.image_url, { responseType: "blob" })
      .then(({ data }) => {
        const imageType = data.type.split(";")[0].toLowerCase();
        if (!["image/png", "image/jpeg"].includes(imageType)) {
          throw new Error("Unsupported image type.");
        }
        if (!active) return;
        objectUrl = URL.createObjectURL(data);
        setImageSource(objectUrl);
      })
      .catch(() => {
        if (active) setError("Could not load this announcement image.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [currentImage?.image_url, isOpen]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setIsOpen(false);
        setZoom(1);
      } else if (event.key === "ArrowLeft" && currentIndex > 0) {
        event.preventDefault();
        setCurrentIndex(currentIndex - 1);
        setZoom(1);
      } else if (event.key === "ArrowRight" && currentIndex < imageList.length - 1) {
        event.preventDefault();
        setCurrentIndex(currentIndex + 1);
        setZoom(1);
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [currentIndex, imageList.length, isOpen]);

  if (!imageList.length) return null;

  const close = () => {
    setIsOpen(false);
    setZoom(1);
  };
  const previous = () => {
    if (currentIndex > 0) {
      setCurrentIndex(currentIndex - 1);
      setZoom(1);
    }
  };
  const next = () => {
    if (currentIndex < imageList.length - 1) {
      setCurrentIndex(currentIndex + 1);
      setZoom(1);
    }
  };

  return (
    <>
      <div className="announcement-image-actions">
        <button
          type="button"
          className="btn btn-outline btn-sm"
          onClick={() => {
            setCurrentIndex(0);
            setZoom(1);
            setIsOpen(true);
          }}
        >
          View Images
        </button>
        <span className="announcement-image-count">
          {imageList.length} {imageList.length === 1 ? "image" : "images"}
        </span>
      </div>
      {isOpen && currentImage && createPortal(
        <div
          className="announcement-image-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) close();
          }}
        >
          <section className="announcement-image-dialog" role="dialog" aria-modal="true" aria-label="Announcement images">
            <header className="announcement-image-toolbar">
              <strong title={currentImage.filename}>{currentImage.filename || "Announcement image"}</strong>
              <span className="announcement-image-position" aria-live="polite">
                {currentIndex + 1} / {imageList.length}
              </span>
              <button
                ref={closeButton}
                type="button"
                className="announcement-modal-close"
                onClick={close}
                aria-label="Close image gallery"
              >
                ×
              </button>
            </header>
            <div className="announcement-image-stage">
              {imageList.length > 1 && (
                <button
                  type="button"
                  className="announcement-image-navigation previous"
                  onClick={previous}
                  disabled={currentIndex === 0}
                  aria-label="Previous image"
                >
                  ←
                </button>
              )}
              {loading && <span className="muted" role="status">Loading image…</span>}
              {error && <span className="announcement-image-error" role="alert">{error}</span>}
              {imageSource && !error && (
                <img
                  src={imageSource}
                  alt={currentImage.filename || "Announcement attachment"}
                  style={{ transform: `scale(${zoom})` }}
                />
              )}
              {imageList.length > 1 && (
                <button
                  type="button"
                  className="announcement-image-navigation next"
                  onClick={next}
                  disabled={currentIndex === imageList.length - 1}
                  aria-label="Next image"
                >
                  →
                </button>
              )}
            </div>
            <div className="announcement-image-controls" aria-label="Image zoom controls">
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => setZoom((current) => Math.max(MIN_ZOOM, current - ZOOM_STEP))}
                disabled={zoom <= MIN_ZOOM}
                aria-label="Zoom out"
              >
                −
              </button>
              <span>{Math.round(zoom * 100)}%</span>
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => setZoom((current) => Math.min(MAX_ZOOM, current + ZOOM_STEP))}
                disabled={zoom >= MAX_ZOOM}
                aria-label="Zoom in"
              >
                +
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setZoom(1)}>
                Fit to screen
              </button>
            </div>
          </section>
        </div>,
        document.body,
      )}
    </>
  );
}

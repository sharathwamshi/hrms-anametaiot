import { useEffect, useState } from "react";
import client from "../api/client";

const PRIVATE_PROFILE_PHOTO = /^\/employees\/\d+\/profile-photo\/[a-f0-9]{32}$/;

export default function EmployeeAvatar({ src, alt = "", className, fallback }) {
  const [loadedPhoto, setLoadedPhoto] = useState(null);
  const [failedSrc, setFailedSrc] = useState(null);
  const isPrivatePhoto = typeof src === "string" && PRIVATE_PROFILE_PHOTO.test(src);

  useEffect(() => {
    let cancelled = false;
    let objectUrl = null;
    setFailedSrc(null);

    if (!src) {
      setLoadedPhoto(null);
      return () => {};
    }
    if (!isPrivatePhoto) {
      setLoadedPhoto({ path: src, url: src });
      return () => {};
    }

    setLoadedPhoto(null);
    client.get(src, { responseType: "blob" })
      .then(({ data }) => {
        objectUrl = URL.createObjectURL(data);
        if (cancelled) {
          URL.revokeObjectURL(objectUrl);
          return;
        }
        setLoadedPhoto({ path: src, url: objectUrl });
      })
      .catch(() => {
        if (!cancelled) setFailedSrc(src);
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src, isPrivatePhoto]);

  const imageSrc = isPrivatePhoto
    ? loadedPhoto?.path === src ? loadedPhoto.url : null
    : loadedPhoto?.path === src ? loadedPhoto.url : src;
  if (!imageSrc || failedSrc === src) return fallback || null;

  return (
    <img
      className={className}
      src={imageSrc}
      alt={alt}
      onError={() => setFailedSrc(src)}
    />
  );
}
